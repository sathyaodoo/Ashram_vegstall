# -*- coding: utf-8 -*-
import pytz

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from odoo.addons.santhigiri_stores.models.fy_sequence import next_number

COOKING_STATES = [
    ('draft', 'Draft'),
    ('done', 'Cooked'),
    ('cancel', 'Cancelled'),
]

MEAL_SESSIONS = [
    ('breakfast', 'Breakfast'),
    ('lunch', 'Lunch'),
    ('snacks', 'Snacks'),
    ('dinner', 'Dinner'),
]

#: Local hour each meal session starts at; the default session is the one
#: running now.
MEAL_SESSION_START = [(0, 'breakfast'), (11, 'lunch'), (16, 'snacks'), (19, 'dinner')]


def _variance_pct(expected, actual):
    return (actual - expected) / expected * 100.0 if expected else 0.0


class KitchenCooking(models.Model):
    _name = 'kitchen.cooking'
    _description = 'Cooking Entry'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(
        string='Reference', required=True, copy=False, readonly=True,
        default=lambda self: _('New'),
    )
    date = fields.Date(
        string='Date', required=True, default=fields.Date.context_today,
        tracking=True,
    )
    meal_session = fields.Selection(
        selection=MEAL_SESSIONS, string='Meal Session', required=True,
        default=lambda self: self._default_meal_session(), tracking=True,
    )
    state = fields.Selection(
        selection=COOKING_STATES, string='Status', default='draft',
        required=True, copy=False, tracking=True,
    )
    company_id = fields.Many2one(
        comodel_name='res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True,
    )
    department_id = fields.Many2one(
        comodel_name='stock.location', string='Cooked In', required=True,
        default=lambda self: self.env.company._kitchen_find_department('KIT'),
        domain="[('kitchen_role', '=', 'preparation'), ('company_id', 'in', [company_id, False])]",
        check_company=True,
        help='The department whose stock the ingredients are taken from.',
    )
    product_id = fields.Many2one(
        comodel_name='product.product', string='Item', required=True,
        domain="[('kitchen_item_type', '=', 'semi'), '|', ('kitchen_item_type', '=', 'dish'), ('dish_preparation', '=', 'batch')]",
        tracking=True,
    )
    kitchen_item_type = fields.Selection(related='product_id.kitchen_item_type')
    bom_id = fields.Many2one(
        comodel_name='mrp.bom', string='Recipe', readonly=True,
        compute='_compute_bom_id', store=True, precompute=True,
        help='The approved recipe version in force on the cooking date.',
    )
    expected_wastage = fields.Float(related='bom_id.expected_wastage')
    portion_size = fields.Char(related='bom_id.portion_size')
    batches = fields.Float(
        string='Batches', default=1.0, required=True, digits='Product Unit',
        help='How many times the recipe was cooked.',
    )
    uom_id = fields.Many2one(related='bom_id.product_uom_id', string='Unit')
    expected_qty = fields.Float(
        string='Expected Yield', compute='_compute_expected_qty', store=True,
        digits='Product Unit',
    )
    actual_qty = fields.Float(
        string='Actual Yield', compute='_compute_actual_qty', store=True,
        readonly=False, digits='Product Unit', tracking=True,
        help='What actually came out of the pot.',
    )
    yield_variance_qty = fields.Float(
        string='Yield Variance', compute='_compute_yield_variance',
        store=True, digits='Product Unit',
    )
    yield_variance_pct = fields.Float(
        string='Yield Variance (%)', compute='_compute_yield_variance',
        store=True, digits=(16, 1),
    )
    output_location_id = fields.Many2one(
        comodel_name='stock.location', string='Goes To',
        compute='_compute_output_location_id', store=True,
        help='Dishes go to Ready Food; semi-finished items stay in the '
             'department as ingredients for other recipes.',
    )
    line_ids = fields.One2many(
        comodel_name='kitchen.cooking.line', inverse_name='cooking_id',
        string='Ingredients', compute='_compute_line_ids', store=True,
        readonly=False, copy=True,
    )
    needs_reason = fields.Boolean(compute='_compute_needs_reason')
    deviation_reason = fields.Text(
        string='Reason for Variance', tracking=True,
        help='Required when the yield or an ingredient differs from the '
             'recipe by more than its expected wastage.',
    )
    cooked_by_id = fields.Many2one(
        comodel_name='res.users', string='Cooked By',
        default=lambda self: self.env.user,
    )
    notes = fields.Text(string='Notes')
    production_id = fields.Many2one(
        comodel_name='mrp.production', string='Manufacturing Order',
        readonly=True, copy=False,
    )
    total_cost = fields.Float(
        string='Ingredient Cost', readonly=True, copy=False,
        digits='Product Price',
    )
    unit_cost = fields.Float(
        string='Cost per Unit', readonly=True, copy=False,
        digits='Product Price',
    )
    currency_id = fields.Many2one(related='company_id.currency_id')

    # ------------------------------------------------------------------
    # Defaults and computes
    # ------------------------------------------------------------------

    @api.model
    def _default_meal_session(self):
        tz = pytz.timezone(self.env.user.tz or 'Asia/Kolkata')
        hour = fields.Datetime.now().replace(tzinfo=pytz.utc).astimezone(tz).hour
        session = 'breakfast'
        for start, name in MEAL_SESSION_START:
            if hour >= start:
                session = name
        return session

    @api.depends('product_id', 'date', 'company_id')
    def _compute_bom_id(self):
        for cooking in self:
            if cooking.state != 'draft':
                continue
            if not cooking.product_id:
                cooking.bom_id = False
                continue
            cooking.bom_id = self.env['mrp.bom']._kitchen_recipe_for(
                cooking.product_id, cooking.date or fields.Date.context_today(cooking),
                cooking.company_id or self.env.company,
            )

    @api.depends('bom_id', 'batches')
    def _compute_expected_qty(self):
        for cooking in self:
            cooking.expected_qty = cooking.bom_id.product_qty * cooking.batches

    @api.depends('expected_qty')
    def _compute_actual_qty(self):
        for cooking in self:
            if cooking.state == 'draft':
                cooking.actual_qty = cooking.expected_qty

    @api.depends('expected_qty', 'actual_qty')
    def _compute_yield_variance(self):
        for cooking in self:
            cooking.yield_variance_qty = cooking.actual_qty - cooking.expected_qty
            cooking.yield_variance_pct = _variance_pct(cooking.expected_qty, cooking.actual_qty)

    @api.depends('product_id', 'department_id', 'company_id')
    def _compute_output_location_id(self):
        for cooking in self:
            if cooking.kitchen_item_type == 'dish':
                company = cooking.company_id or self.env.company
                cooking.output_location_id = company._kitchen_ready_location()
            else:
                cooking.output_location_id = cooking.department_id

    @api.depends('bom_id', 'batches')
    def _compute_line_ids(self):
        for cooking in self:
            if cooking.state != 'draft':
                continue
            commands = [Command.clear()]
            if cooking.bom_id and cooking.batches > 0:
                _boms, lines = cooking.bom_id.explode(cooking.product_id, cooking.batches)
                for bom_line, line_data in lines:
                    commands.append(Command.create({
                        'bom_line_id': bom_line.id,
                        'product_id': bom_line.product_id.id,
                        'uom_id': bom_line.product_uom_id.id,
                        'expected_qty': line_data['qty'],
                        'actual_qty': line_data['qty'],
                    }))
            cooking.line_ids = commands

    @api.depends('yield_variance_pct', 'expected_wastage', 'line_ids.variance_pct')
    def _compute_needs_reason(self):
        for cooking in self:
            cooking.needs_reason = cooking._kitchen_out_of_tolerance()

    def _kitchen_out_of_tolerance(self):
        self.ensure_one()
        tolerance = self.expected_wastage + 0.01
        if abs(self.yield_variance_pct) > tolerance:
            return True
        return any(abs(line.variance_pct) > tolerance for line in self.line_ids)

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                company_id = vals.get('company_id', self.env.company.id)
                vals['name'] = next_number(
                    self.with_company(company_id), 'kitchen.cooking', 'COOK',
                    vals.get('date'),
                ) or _('New')
        return super().create(vals_list)

    def unlink(self):
        if self.filtered(lambda c: c.state == 'done'):
            raise UserError(_('A cooked entry cannot be deleted.'))
        return super().unlink()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_cook(self):
        """Post the Cooking Entry: ingredients out of the department, the
        cooked item into its output location."""
        for cooking in self:
            cooking._kitchen_check_can_cook()
            production = cooking._kitchen_post_production()
            raw_moves = production.move_raw_ids.filtered(lambda m: m.state == 'done')
            if 'value' in raw_moves._fields:
                # Valued stock moves (stock_account): what the ingredients
                # really cost, average or FIFO.
                total_cost = abs(sum(raw_moves.mapped('value')))
            else:
                total_cost = sum(
                    line.uom_id._compute_quantity(line.actual_qty, line.product_id.uom_id)
                    * line.product_id.standard_price
                    for line in cooking.line_ids
                )
            cooking.write({
                'state': 'done',
                'production_id': production.id,
                'total_cost': total_cost,
                'unit_cost': total_cost / cooking.actual_qty,
            })
        return True

    def action_cancel(self):
        if self.filtered(lambda c: c.state == 'done'):
            raise UserError(_('A cooked entry cannot be cancelled.'))
        self.write({'state': 'cancel'})

    def action_reset_draft(self):
        self.filtered(lambda c: c.state == 'cancel').write({'state': 'draft'})

    def action_view_production(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mrp.production',
            'res_id': self.production_id.id,
            'view_mode': 'form',
        }

    # ------------------------------------------------------------------
    # Posting
    # ------------------------------------------------------------------

    def _kitchen_check_can_cook(self):
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_('%s is not a draft.', self.name))
        if not self.bom_id:
            raise UserError(_(
                '%(item)s has no approved recipe in force on %(date)s.',
                item=self.product_id.display_name, date=self.date,
            ))
        if self.batches <= 0 or self.actual_qty <= 0:
            raise UserError(_('Enter the batches cooked and the actual yield.'))
        if not self.output_location_id:
            raise UserError(_(
                'No Ready Food location for %s. Run Kitchen > Configuration > '
                'Set Up Kitchen.', self.company_id.name,
            ))
        if self.needs_reason and not (self.deviation_reason or '').strip():
            raise UserError(_(
                'The yield or an ingredient differs from the recipe by more '
                'than its expected wastage (%s%%). Enter the reason for the '
                'variance.', self.expected_wastage,
            ))
        short = []
        for line in self.line_ids.filtered(lambda l: l.actual_qty > 0):
            if line.uom_id.compare(line.available_qty, line.actual_qty) < 0:
                short.append(_(
                    '%(item)s: needs %(need)s %(uom)s, %(dept)s has %(have)s',
                    item=line.product_id.display_name, need=line.actual_qty,
                    uom=line.uom_id.name, dept=self.department_id.name,
                    have=line.available_qty,
                ))
        if short:
            raise UserError(_(
                'Not enough stock in %(dept)s to cook %(item)s. Raise a '
                'Material Requisition for:\n%(lines)s',
                dept=self.department_id.display_name,
                item=self.product_id.display_name, lines='\n'.join(short),
            ))

    def _kitchen_post_production(self):
        """Run the cooking through a Manufacturing Order, so stock moves,
        valuation and traceability are Odoo's own."""
        self.ensure_one()
        cooking_type = self.company_id._kitchen_cooking_type()
        Production = self.env['mrp.production'].sudo().with_company(self.company_id)
        production = Production.create({
            'product_id': self.product_id.id,
            'product_qty': self.expected_qty,
            'product_uom_id': self.uom_id.id,
            'bom_id': self.bom_id.id,
            'picking_type_id': cooking_type.id,
            'location_src_id': self.department_id.id,
            'location_dest_id': self.output_location_id.id,
            'company_id': self.company_id.id,
            'origin': self.name,
        })
        production.action_confirm()
        # Batch-tracked ingredients: the batches with the nearest expiry,
        # never expired ones.
        production.action_assign()
        self._kitchen_before_done(production)
        production.qty_producing = self.actual_qty
        production._set_qty_producing()

        # The ingredients actually used, not the recipe scaled to the yield.
        actual = {line.bom_line_id: line for line in self.line_ids}
        for move in production.move_raw_ids:
            line = actual.get(move.bom_line_id)
            qty = line.uom_id._compute_quantity(line.actual_qty, move.product_uom) if line else 0.0
            move.quantity = qty
            move.picked = True
        short = production.move_raw_ids.filtered(
            lambda m: m.has_tracking != 'none' and m.product_uom.compare(
                sum(m.move_line_ids.filtered('lot_id').mapped('quantity')), m.quantity) < 0)
        if short:
            raise UserError(_(
                'Not enough unexpired %(items)s in %(dept)s to cook %(item)s.',
                items=', '.join(short.product_id.mapped('display_name')),
                dept=self.department_id.display_name, item=self.product_id.display_name,
            ))
        production.with_context(
            skip_consumption=True, skip_backorder=True, skip_redirection=True,
        ).button_mark_done()
        if production.state != 'done':
            raise UserError(_('The cooking for %s could not be posted.', self.name))
        return production


    def _kitchen_before_done(self, production):
        """Last step before the Manufacturing Order is produced: other
        departments' modules give the output its batch here."""
        return


class KitchenCookingLine(models.Model):
    _name = 'kitchen.cooking.line'
    _description = 'Cooking Entry Ingredient'
    _order = 'cooking_id, id'

    cooking_id = fields.Many2one(
        comodel_name='kitchen.cooking', string='Cooking Entry', required=True,
        ondelete='cascade', index=True,
    )
    company_id = fields.Many2one(related='cooking_id.company_id', store=True)
    bom_line_id = fields.Many2one(comodel_name='mrp.bom.line', string='Recipe Line')
    product_id = fields.Many2one(
        comodel_name='product.product', string='Ingredient', required=True,
    )
    uom_id = fields.Many2one(comodel_name='uom.uom', string='Unit', required=True)
    expected_qty = fields.Float(string='Recipe Qty', digits='Product Unit')
    actual_qty = fields.Float(string='Used Qty', digits='Product Unit')
    variance_qty = fields.Float(
        string='Variance', compute='_compute_variance', store=True,
        digits='Product Unit',
    )
    variance_pct = fields.Float(
        string='Variance (%)', compute='_compute_variance', store=True,
        digits=(16, 1),
    )
    available_qty = fields.Float(
        string='In Stock', compute='_compute_available_qty',
        digits='Product Unit',
        help='On hand in the department the item is cooked in, expired batches left out.',
    )

    @api.depends('expected_qty', 'actual_qty')
    def _compute_variance(self):
        for line in self:
            line.variance_qty = line.actual_qty - line.expected_qty
            line.variance_pct = _variance_pct(line.expected_qty, line.actual_qty)

    @api.depends('product_id', 'uom_id', 'cooking_id.department_id')
    def _compute_available_qty(self):
        for line in self:
            department = line.cooking_id.department_id
            if not (line.product_id and department):
                line.available_qty = 0.0
                continue
            usable = line.product_id._stores_usable_qty(department)
            line.available_qty = line.product_id.uom_id._compute_quantity(usable, line.uom_id)
