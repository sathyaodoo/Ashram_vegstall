# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta, timezone

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

CLOSE_STATES = [
    ('draft', 'Counting'),
    ('done', 'Closed'),
]


class KitchenDayClose(models.Model):
    """End of the day: count what is left of the cooked food and decide
    where it goes - carried forward to tomorrow, sent to the Ashram or
    written off - so the stock the POS sells from starts the next day
    right, and the day's cooked / sold / left figures can be compared."""
    _name = 'kitchen.day.close'
    _description = 'Kitchen Day Close'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(compute='_compute_name', store=True)
    date = fields.Date(
        required=True, default=fields.Date.context_today, tracking=True,
        readonly=True,
    )
    company_id = fields.Many2one(
        comodel_name='res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True, readonly=True,
    )
    state = fields.Selection(
        selection=CLOSE_STATES, string='Status', default='draft',
        required=True, copy=False, tracking=True,
    )
    line_ids = fields.One2many(
        comodel_name='kitchen.day.close.line', inverse_name='close_id',
        string='Leftovers',
    )
    closed_by_id = fields.Many2one(comodel_name='res.users', string='Closed By', readonly=True)
    date_closed = fields.Datetime(string='Closed At', readonly=True)
    notes = fields.Text()
    move_ids = fields.Many2many(
        comodel_name='stock.move', string='Stock Moves', readonly=True, copy=False,
    )
    currency_id = fields.Many2one(related='company_id.currency_id')
    wastage_value = fields.Monetary(compute='_compute_values', store=True)
    ashram_value = fields.Monetary(string='Ashram Value', compute='_compute_values', store=True)
    shortage_value = fields.Monetary(compute='_compute_values', store=True)

    _company_date_uniq = models.Constraint(
        'unique (company_id, date)',
        'This day already has a close. Open it instead of starting another.',
    )

    @api.depends('date')
    def _compute_name(self):
        for close in self:
            close.name = _('Day Close %s', close.date and close.date.strftime('%d/%m/%Y') or '')

    @api.depends('line_ids.wastage_value', 'line_ids.ashram_value', 'line_ids.shortage_value')
    def _compute_values(self):
        for close in self:
            close.wastage_value = sum(close.line_ids.mapped('wastage_value'))
            close.ashram_value = sum(close.line_ids.mapped('ashram_value'))
            close.shortage_value = sum(close.line_ids.mapped('shortage_value'))

    @api.model_create_multi
    def create(self, vals_list):
        closes = super().create(vals_list)
        closes._kitchen_load_lines()
        return closes

    def unlink(self):
        if self.filtered(lambda c: c.state == 'done'):
            raise UserError(_('A closed day cannot be deleted.'))
        return super().unlink()

    # ------------------------------------------------------------------
    # Counting sheet
    # ------------------------------------------------------------------

    def action_refresh(self):
        """Read the stock again; the counts already entered are kept."""
        self._kitchen_load_lines()
        return True

    def _kitchen_locations(self):
        """Ready Food (dishes) and the departments that cook (semi-finished
        items such as batter and sambar)."""
        self.ensure_one()
        company = self.company_id
        return company._kitchen_ready_location(), company._kitchen_department_locations()

    def _kitchen_day_bounds(self):
        self.ensure_one()
        # The same clock as the date's default (context_today).
        tz = self.env.tz
        start = tz.localize(datetime.combine(self.date, time.min)).astimezone(timezone.utc).replace(tzinfo=None)
        return start, start + timedelta(days=1)

    def _kitchen_load_lines(self):
        for close in self.filtered(lambda c: c.state == 'draft'):
            ready, departments = close._kitchen_locations()
            if not ready:
                raise UserError(_(
                    'No Ready Food location for %s. Run Kitchen > Configuration > Set Up Kitchen.',
                    close.company_id.name,
                ))
            start, end = close._kitchen_day_bounds()
            Product = self.env['product.product'].with_company(close.company_id)
            kinds = [(ready, 'dish')] + [(dept, 'semi') for dept in departments]

            found = {}
            for location, kind in kinds:
                Move = self.env['stock.move'].sudo()
                moved = Move.search([
                    ('state', '=', 'done'),
                    ('date', '>=', start), ('date', '<', end),
                    ('product_id.kitchen_item_type', '=', kind),
                    '|', ('location_id', '=', location.id), ('location_dest_id', '=', location.id),
                ])
                on_hand = self.env['stock.quant'].sudo().search([
                    ('location_id', '=', location.id),
                    ('product_id.kitchen_item_type', '=', kind),
                    ('quantity', '!=', 0),
                ]).product_id
                for product in moved.product_id | on_hand:
                    moves = moved.filtered(lambda m: m.product_id == product and m.location_id != m.location_dest_id)
                    in_qty = sum(moves.filtered(lambda m: m.location_dest_id == location).mapped('product_qty'))
                    out_qty = sum(moves.filtered(lambda m: m.location_id == location).mapped('product_qty'))
                    expected = Product.browse(product.id).with_context(location=location.id).qty_available
                    found[product.id, location.id] = {
                        'product_id': product.id,
                        'location_id': location.id,
                        'opening_qty': expected - in_qty + out_qty,
                        'in_qty': in_qty,
                        'out_qty': out_qty,
                        'expected_qty': expected,
                        'unit_cost': product.with_company(close.company_id).standard_price,
                    }

            commands = []
            for line in close.line_ids:
                vals = found.pop((line.product_id.id, line.location_id.id), None)
                if vals:
                    commands.append(Command.update(line.id, vals))
                elif not (line.counted_qty or line.wastage_qty or line.ashram_qty):
                    commands.append(Command.delete(line.id))
            for vals in found.values():
                if not (vals['expected_qty'] or vals['in_qty'] or vals['out_qty']):
                    continue
                commands.append(Command.create(dict(vals, **close._kitchen_proposal(vals))))
            close.line_ids = commands

    def _kitchen_proposal(self, vals):
        """Counted = what the system has; it goes where the item's
        "Leftover Goes To" says."""
        product = self.env['product.product'].browse(vals['product_id'])
        left = max(vals['expected_qty'], 0.0)
        action = product.kitchen_leftover_action or 'carry'
        return {
            'counted_qty': left,
            'wastage_qty': left if action == 'waste' else 0.0,
            'ashram_qty': left if action == 'ashram' else 0.0,
        }

    # ------------------------------------------------------------------
    # Closing
    # ------------------------------------------------------------------

    def action_close(self):
        if not self.env.user.has_group('santhigiri_kitchen.group_kitchen_manager'):
            raise UserError(_('Only a Kitchen Manager can close the day.'))
        for close in self:
            if close.state != 'draft':
                raise UserError(_('%s is already closed.', close.name))
            if close.date > fields.Date.context_today(close):
                raise UserError(_('A day can only be closed once it has started.'))
            close._kitchen_check_open_orders()
            close._kitchen_load_lines()
            close._kitchen_check_counts()
            close._kitchen_post()
            close.write({
                'state': 'done',
                'closed_by_id': self.env.uid,
                'date_closed': fields.Datetime.now(),
            })
        return True

    def _kitchen_check_open_orders(self):
        """Dishes on unpaid table orders are still in Ready Food until the
        bill is paid: counting now would call them leftovers."""
        self.ensure_one()
        orders = self.env['pos.order'].sudo().search([
            ('state', '=', 'draft'),
            ('company_id', '=', self.company_id.id),
            ('config_id.is_kitchen_pos', '=', True),
            ('lines.product_id.kitchen_item_type', '=', 'dish'),
        ])
        if orders:
            raise UserError(_(
                'Some tables have not paid yet: %s. Take payment or cancel '
                'these orders in the POS, then close the day.',
                ', '.join(order._kitchen_ticket_name() for order in orders),
            ))

    def _kitchen_check_counts(self):
        self.ensure_one()
        wrong = []
        for line in self.line_ids:
            rounding = line.uom_id.rounding
            if min(line.counted_qty, line.wastage_qty, line.ashram_qty) < 0:
                wrong.append(_('%s: quantities cannot be negative', line.product_id.display_name))
            elif line.carry_qty < -rounding / 2:
                wrong.append(_(
                    '%(item)s: wastage %(waste)s + Ashram %(ashram)s is more than the %(counted)s counted',
                    item=line.product_id.display_name, waste=line.wastage_qty,
                    ashram=line.ashram_qty, counted=line.counted_qty,
                ))
        if wrong:
            raise UserError(_('Check the counts:\n%s', '\n'.join(wrong)))

    def _kitchen_post(self):
        """Stock follows the count: a difference with the system is an
        inventory adjustment, then wastage and the Ashram's share leave
        for their locations. What is left is carried forward."""
        self.ensure_one()
        company = self.company_id
        waste = company._kitchen_leftover_location('waste')
        ashram = company._kitchen_leftover_location('ashram')
        moves = self.env['stock.move']
        for line in self.line_ids:
            product = line.product_id.with_company(company)
            diff = line.counted_qty - line.expected_qty
            if not line.uom_id.is_zero(diff):
                loss = product.property_stock_inventory or self.env['stock.location'].sudo().search([
                    ('usage', '=', 'inventory'), ('company_id', '=', company.id),
                    ('kitchen_role', '=', False),
                ], limit=1)
                src, dest = (loss, line.location_id) if diff > 0 else (line.location_id, loss)
                moves |= self._kitchen_move(line, abs(diff), src, dest, is_inventory=True)
            if not line.uom_id.is_zero(line.wastage_qty):
                moves |= self._kitchen_move(line, line.wastage_qty, line.location_id, waste)
            if not line.uom_id.is_zero(line.ashram_qty):
                moves |= self._kitchen_move(line, line.ashram_qty, line.location_id, ashram)
        self.move_ids = moves

    def _kitchen_move(self, line, qty, src, dest, is_inventory=False):
        product = line.product_id
        values = {
            'product_id': product.id,
            'product_uom': line.uom_id.id,
            'product_uom_qty': qty,
            'company_id': self.company_id.id,
            'location_id': src.id,
            'location_dest_id': dest.id,
            'origin': self.name,
            'picked': True,
            'is_inventory': is_inventory,
            'move_line_ids': [Command.create({
                'product_id': product.id,
                'product_uom_id': line.uom_id.id,
                'quantity': qty,
                'location_id': src.id,
                'location_dest_id': dest.id,
            })],
        }
        if is_inventory:
            values['inventory_name'] = _('%s: count difference', self.name)
        move = self.env['stock.move'].sudo().create(values)
        move._action_done()
        return move

    def action_view_moves(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Stock Moves'),
            'res_model': 'stock.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.move_ids.ids)],
        }


class KitchenDayCloseLine(models.Model):
    _name = 'kitchen.day.close.line'
    _description = 'Kitchen Day Close Line'
    _order = 'close_id, location_id, product_id'

    close_id = fields.Many2one(
        comodel_name='kitchen.day.close', required=True, ondelete='cascade', index=True,
    )
    date = fields.Date(related='close_id.date', store=True)
    state = fields.Selection(related='close_id.state', store=True)
    company_id = fields.Many2one(related='close_id.company_id', store=True)
    currency_id = fields.Many2one(related='close_id.currency_id')
    product_id = fields.Many2one(comodel_name='product.product', string='Item', required=True, readonly=True)
    kitchen_item_type = fields.Selection(related='product_id.kitchen_item_type', store=True)
    location_id = fields.Many2one(comodel_name='stock.location', string='Kept In', required=True, readonly=True)
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    opening_qty = fields.Float(string='Opening', digits='Product Unit', readonly=True,
                               help='In stock when the day started: last close carried forward.')
    in_qty = fields.Float(string='Cooked', digits='Product Unit', readonly=True,
                          help='Came in during the day: cooked, issued or returned.')
    out_qty = fields.Float(string='Sold / Used', digits='Product Unit', readonly=True,
                           help='Went out during the day: sold at the tables, or used in other recipes.')
    expected_qty = fields.Float(string='System Qty', digits='Product Unit', readonly=True,
                                help='What should be left: opening + cooked - sold / used.')
    counted_qty = fields.Float(string='Counted', digits='Product Unit',
                               help='What is actually left, counted at closing.')
    wastage_qty = fields.Float(string='Wastage', digits='Product Unit')
    wastage_reason_id = fields.Many2one('stock.scrap.reason.tag', string='Wastage Reason',
                                        help='Why it was thrown away (Stores > Configuration > Wastage Reasons).')
    ashram_qty = fields.Float(string='To Ashram', digits='Product Unit')
    carry_qty = fields.Float(string='Carry Forward', digits='Product Unit',
                             compute='_compute_quantities', store=True,
                             help='Counted - wastage - Ashram: stays in stock for tomorrow.')
    shortage_qty = fields.Float(string='Short', digits='Product Unit',
                                compute='_compute_quantities', store=True,
                                help='System qty - counted: missing without a record. '
                                     'Negative when more was counted than expected.')
    unit_cost = fields.Float(string='Unit Cost', digits='Product Price', readonly=True)
    wastage_value = fields.Monetary(compute='_compute_values', store=True)
    ashram_value = fields.Monetary(string='Ashram Value', compute='_compute_values', store=True)
    shortage_value = fields.Monetary(compute='_compute_values', store=True)

    @api.depends('counted_qty', 'wastage_qty', 'ashram_qty', 'expected_qty')
    def _compute_quantities(self):
        for line in self:
            line.carry_qty = line.counted_qty - line.wastage_qty - line.ashram_qty
            line.shortage_qty = line.expected_qty - line.counted_qty

    @api.depends('wastage_qty', 'ashram_qty', 'shortage_qty', 'unit_cost')
    def _compute_values(self):
        for line in self:
            line.wastage_value = line.wastage_qty * line.unit_cost
            line.ashram_value = line.ashram_qty * line.unit_cost
            line.shortage_value = line.shortage_qty * line.unit_cost

    @api.onchange('counted_qty')
    def _onchange_counted_qty(self):
        """A recount moves the whole leftover to where it was going."""
        if self.wastage_qty and not self.ashram_qty:
            self.wastage_qty = self.counted_qty
        elif self.ashram_qty and not self.wastage_qty:
            self.ashram_qty = self.counted_qty
