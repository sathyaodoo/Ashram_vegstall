# -*- coding: utf-8 -*-
"""Stock Count: a physical (cycle or full) count of a Stores location.

The count sheet lists what the system expects, batch by batch; the counted
quantity is entered against it, every difference needs a reason, and only
once the manager approves is the stock corrected - by the difference, so
sales made while the count was waiting do not get counted twice.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .fy_sequence import next_number

COUNT_STATES = [
    ('draft', 'Counting'),
    ('to_approve', 'Waiting Approval'),
    ('done', 'Done'),
    ('rejected', 'Rejected'),
    ('cancel', 'Cancelled'),
]

COUNT_SCOPES = [
    ('all', 'Everything in the Location'),
    ('category', 'Some Categories (cycle count)'),
    ('items', 'Some Items (cycle count)'),
]

VARIANCE_REASONS = [
    ('damage', 'Damaged / Spoiled, not reported'),
    ('billing', 'Billing Error'),
    ('receipt', 'Receipt / Issue Error'),
    ('theft', 'Missing / Theft'),
    ('weight', 'Weight Loss (loose items)'),
    ('found', 'Found / Not Recorded'),
    ('other', 'Other'),
]


class StoresStockCount(models.Model):
    _name = 'stores.stock.count'
    _description = 'Stock Count'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default=lambda self: _('New'))
    date = fields.Date(string='Count Date', required=True, default=fields.Date.context_today, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    location_id = fields.Many2one(
        'stock.location', string='Location', required=True, check_company=True, tracking=True,
        domain="[('is_stores_location', '=', True), ('company_id', 'in', [company_id, False])]",
    )
    scope = fields.Selection(COUNT_SCOPES, string='Count', required=True, default='all')
    categ_ids = fields.Many2many('product.category', string='Categories')
    product_ids = fields.Many2many('product.product', string='Items', domain="[('is_storable', '=', True)]")
    state = fields.Selection(COUNT_STATES, default='draft', required=True, copy=False, tracking=True)
    counted_by_id = fields.Many2one('res.users', string='Counted By', default=lambda self: self.env.user, readonly=True)
    submitted_by_id = fields.Many2one('res.users', string='Submitted By', readonly=True, copy=False)
    approved_by_id = fields.Many2one('res.users', string='Approved By', readonly=True, copy=False)
    reject_reason = fields.Text(string='Rejection Reason', readonly=True, copy=False, tracking=True)
    notes = fields.Text()
    line_ids = fields.One2many('stores.stock.count.line', 'count_id', string='Count Sheet', copy=False)
    move_ids = fields.One2many('stock.move', 'stores_count_id', string='Adjustments', readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    line_count = fields.Integer(string='Lines', compute='_compute_totals', store=True)
    counted_count = fields.Integer(string='Counted', compute='_compute_totals', store=True)
    variance_count = fields.Integer(string='Differences', compute='_compute_totals', store=True)
    shortage_value = fields.Monetary(string='Shortage', compute='_compute_totals', store=True)
    excess_value = fields.Monetary(string='Excess', compute='_compute_totals', store=True)
    variance_value = fields.Monetary(string='Net Variance', compute='_compute_totals', store=True,
                                     help='Excess - shortage at cost.')

    @api.depends('line_ids.counted', 'line_ids.difference_qty', 'line_ids.difference_value')
    def _compute_totals(self):
        for count in self:
            lines = count.line_ids
            differences = lines.filtered(lambda l: l.counted and not l.uom_id.is_zero(l.difference_qty))
            count.line_count = len(lines)
            count.counted_count = len(lines.filtered('counted'))
            count.variance_count = len(differences)
            count.shortage_value = -sum(v for v in differences.mapped('difference_value') if v < 0)
            count.excess_value = sum(v for v in differences.mapped('difference_value') if v > 0)
            count.variance_value = count.excess_value - count.shortage_value

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['name'] = next_number(self.with_company(company), 'stores.stock.count', 'CNT',
                                           vals.get('date')) or _('New')
        return super().create(vals_list)

    def unlink(self):
        if self.filtered(lambda c: c.state == 'done'):
            raise UserError(_('A completed Stock Count cannot be deleted.'))
        return super().unlink()

    # ------------------------------------------------------------------
    # Count sheet
    # ------------------------------------------------------------------

    def _quant_domain(self):
        self.ensure_one()
        domain = [('location_id', 'child_of', self.location_id.id), ('company_id', '=', self.company_id.id),
                  ('product_id.is_storable', '=', True)]
        if self.scope == 'category':
            if not self.categ_ids:
                raise UserError(_('Choose the categories to count.'))
            domain.append(('product_id.categ_id', 'child_of', self.categ_ids.ids))
        elif self.scope == 'items':
            if not self.product_ids:
                raise UserError(_('Choose the items to count.'))
            domain.append(('product_id', 'in', self.product_ids.ids))
        return domain

    def action_load(self):
        """(Re)build the count sheet from what the system holds now; what was
        already counted is kept."""
        for count in self:
            if count.state != 'draft':
                raise UserError(_('%s is no longer being counted.', count.name))
            kept = {(l.location_id, l.product_id, l.lot_id): l for l in count.line_ids}
            groups = self.env['stock.quant'].sudo()._read_group(
                count._quant_domain(), ['location_id', 'product_id', 'lot_id'], ['quantity:sum'])
            new_lines = []
            for location, product, lot, qty in groups:
                line = kept.pop((location, product, lot), None)
                if line:
                    line.system_qty = qty
                elif not product.uom_id.is_zero(qty):
                    new_lines.append({'count_id': count.id, 'location_id': location.id, 'product_id': product.id,
                                      'lot_id': lot.id, 'system_qty': qty})
            # Lines the system no longer holds stay only if counted or added by hand.
            for line in kept.values():
                if line.from_system and not line.counted:
                    line.unlink()
                else:
                    line.system_qty = 0.0
            self.env['stores.stock.count.line'].create(new_lines)
        return True

    def action_view_moves(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('stock.stock_move_action')
        action.update({'domain': [('stores_count_id', '=', self.id)], 'context': {'create': False}})
        return action

    def action_print_sheet(self):
        return self.env.ref('santhigiri_stores.action_report_stock_count_sheet').report_action(self)

    # ------------------------------------------------------------------
    # Steps
    # ------------------------------------------------------------------

    def _can_approve(self):
        self.ensure_one()
        return self.env.user.has_group('santhigiri_stores.group_stores_manager')

    def action_submit(self):
        for count in self:
            if count.state != 'draft':
                raise UserError(_('%s is not being counted.', count.name))
            if not count.line_ids:
                raise UserError(_('Load the count sheet first.'))
            count.line_ids._check_ready()
            count.line_ids._freeze_cost()
            count.write({'state': 'to_approve', 'submitted_by_id': self.env.uid})
        return True

    def action_approve(self):
        """Approved: each difference is booked into stock."""
        for count in self:
            if not count._can_approve():
                raise UserError(_('Only a Stores Manager can approve %s.', count.name))
            if count.state != 'to_approve':
                raise UserError(_('%s is not waiting for approval.', count.name))
            count.line_ids._apply()
            count.write({'state': 'done', 'approved_by_id': self.env.uid})
        return True

    def action_open_reject(self):
        self.ensure_one()
        return self.env['stores.reason'].open_for(self, 'reject')

    def action_reject(self, reason=None):
        if not reason or not reason.strip():
            raise UserError(_('Enter a reason before rejecting.'))
        for count in self:
            if not count._can_approve():
                raise UserError(_('Only a Stores Manager can reject %s.', count.name))
            count.write({'state': 'rejected', 'reject_reason': reason.strip()})
        return True

    def action_reset_draft(self):
        """Back to counting: e.g. to recount the lines the manager doubts."""
        self.filtered(lambda c: c.state in ('to_approve', 'rejected')).write({'state': 'draft', 'reject_reason': False})
        return True

    def action_cancel(self):
        if self.filtered(lambda c: c.state == 'done'):
            raise UserError(_('A completed Stock Count cannot be cancelled.'))
        self.write({'state': 'cancel'})
        return True


class StoresStockCountLine(models.Model):
    _name = 'stores.stock.count.line'
    _description = 'Stock Count Line'
    _order = 'count_id, location_id, product_id, lot_id, id'

    count_id = fields.Many2one('stores.stock.count', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='count_id.company_id', store=True)
    count_location_id = fields.Many2one(related='count_id.location_id', store=True, string='Counted In')
    date = fields.Date(related='count_id.date', store=True)
    state = fields.Selection(related='count_id.state', store=True)
    location_id = fields.Many2one(
        'stock.location', string='Shelf', required=True,
        domain="[('id', 'child_of', count_location_id)]",
    )
    product_id = fields.Many2one('product.product', string='Item', required=True,
                                 domain="[('is_storable', '=', True)]")
    categ_id = fields.Many2one(related='product_id.categ_id', store=True, string='Category')
    tracking = fields.Selection(related='product_id.tracking')
    lot_id = fields.Many2one(
        'stock.lot', string='Batch',
        domain="[('product_id', '=', product_id), ('company_id', 'in', [company_id, False])]",
    )
    expiration_date = fields.Datetime(related='lot_id.expiration_date', string='Expiry')
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    from_system = fields.Boolean(readonly=True, help='Loaded from the system, not added by hand.')
    system_qty = fields.Float(string='System Qty', digits='Product Unit', readonly=True)
    counted_qty = fields.Float(string='Counted Qty', digits='Product Unit')
    counted = fields.Boolean(compute='_compute_counted', store=True, readonly=False,
                             help='Ticked as soon as a count is entered; tick it for a count of zero.')
    difference_qty = fields.Float(string='Difference', digits='Product Unit', compute='_compute_difference', store=True)
    unit_cost = fields.Float(digits='Product Price', compute='_compute_unit_cost', store=True, readonly=False)
    currency_id = fields.Many2one(related='company_id.currency_id')
    difference_value = fields.Monetary(string='Difference Value', compute='_compute_difference', store=True)
    reason = fields.Selection(VARIANCE_REASONS, help='Why the count differs from the system.')
    note = fields.Char()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault('from_system', 'system_qty' in vals)
        return super().create(vals_list)

    @api.depends('counted_qty')
    def _compute_counted(self):
        for line in self:
            line.counted = line.counted or bool(line.counted_qty)

    @api.depends('counted', 'counted_qty', 'system_qty', 'unit_cost')
    def _compute_difference(self):
        for line in self:
            line.difference_qty = line.counted_qty - line.system_qty if line.counted else 0.0
            line.difference_value = line.difference_qty * line.unit_cost

    @api.depends('product_id', 'company_id')
    def _compute_unit_cost(self):
        for line in self:
            line.unit_cost = line.product_id.with_company(line.company_id or self.env.company).standard_price

    def _freeze_cost(self):
        """The cost at submission is the one the manager sees and approves."""
        for line in self:
            line.unit_cost = line.product_id.with_company(line.company_id).standard_price

    def _check_ready(self):
        problems = []
        for line in self:
            name = line.product_id.display_name
            if not line.counted:
                problems.append(_('%s: not counted yet (tick Counted for a count of zero)', name))
                continue
            if line.uom_id.compare(line.counted_qty, 0) < 0:
                problems.append(_('%s: the count cannot be negative', name))
            if line.product_id.tracking != 'none' and not line.lot_id and not line.uom_id.is_zero(line.counted_qty):
                problems.append(_('%s: choose the batch', name))
            if not line.uom_id.is_zero(line.difference_qty) and not line.reason:
                problems.append(_('%s: give the reason for the difference', name))
        if problems:
            raise UserError('\n'.join(problems))

    def _apply(self):
        """Move each difference in or out of the shelf as an inventory
        adjustment, like Odoo's own, tagged with the count."""
        move_vals = []
        for line in self.filtered(lambda l: l.counted and not l.uom_id.is_zero(l.difference_qty)):
            product = line.product_id.with_company(line.company_id)
            loss = product.property_stock_inventory
            if not loss:
                raise UserError(_('%s has no inventory loss location.', product.display_name))
            src, dest = (loss, line.location_id) if line.difference_qty > 0 else (line.location_id, loss)
            qty = abs(line.difference_qty)
            move_vals.append({
                'product_id': product.id, 'product_uom': line.uom_id.id, 'product_uom_qty': qty,
                'company_id': line.company_id.id, 'state': 'confirmed',
                'location_id': src.id, 'location_dest_id': dest.id,
                'is_inventory': True, 'picked': True,
                'inventory_name': line.count_id.name, 'stores_count_id': line.count_id.id,
                'move_line_ids': [fields.Command.create({
                    'product_id': product.id, 'product_uom_id': line.uom_id.id, 'quantity': qty,
                    'location_id': src.id, 'location_dest_id': dest.id,
                    'company_id': line.company_id.id, 'lot_id': line.lot_id.id,
                })],
            })
        if move_vals:
            moves = self.env['stock.move'].sudo().with_context(inventory_mode=False).create(move_vals)
            moves.with_context(ignore_dest_packages=True)._action_done()


class StockMove(models.Model):
    _inherit = 'stock.move'

    stores_count_id = fields.Many2one('stores.stock.count', string='Stock Count', readonly=True, index='btree_not_null')
