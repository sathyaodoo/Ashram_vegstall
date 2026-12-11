# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

RECIPE_STATES = [
    ('draft', 'Draft'),
    ('approved', 'Approved'),
]

#: What an approved recipe may no longer change: a Cooking Entry made with
#: it must stay explainable by the recipe it names.
LOCKED_FIELDS = {
    'product_tmpl_id', 'product_id', 'product_qty', 'product_uom_id',
    'bom_line_ids', 'byproduct_ids', 'type', 'recipe_version',
    'effective_date', 'expected_wastage',
}


class MrpBom(models.Model):
    _inherit = 'mrp.bom'

    is_kitchen_recipe = fields.Boolean(
        string='Kitchen Recipe', compute='_compute_is_kitchen_recipe',
        store=True, index=True,
    )
    recipe_version = fields.Integer(string='Version', default=1, copy=False)
    effective_date = fields.Date(
        string='Effective From', default=fields.Date.context_today,
        copy=False,
        help='Cooking on or after this date uses this version, until a later '
             'approved version takes over.',
    )
    recipe_state = fields.Selection(
        selection=RECIPE_STATES, string='Recipe Status', default='draft',
        required=True, copy=False, tracking=True,
    )
    approved_by_id = fields.Many2one(
        comodel_name='res.users', string='Approved By', readonly=True,
        copy=False,
    )
    approved_on = fields.Date(string='Approved On', readonly=True, copy=False)
    portion_size = fields.Char(
        string='Portion Size', help='Standard serving, e.g. "1 plate - 350 g".',
    )
    cook_time = fields.Float(
        string='Cook Time (min)',
        help='Standard time to cook one batch; used for labour costing.',
    )
    expected_wastage = fields.Float(
        string='Expected Wastage (%)',
        help='Normal loss for one batch. A Cooking Entry whose yield or '
             'ingredients differ by more than this needs a reason.',
    )
    allergens = fields.Char(string='Allergens / Nutrition')
    recipe_note = fields.Html(string='Method')
    recipe_cost = fields.Float(
        string='Batch Cost', compute='_compute_recipe_cost',
        digits='Product Price',
        help='Raw material cost of one batch at current item costs.',
    )
    portion_cost = fields.Float(
        string='Cost per Unit', compute='_compute_recipe_cost',
        digits='Product Price',
    )
    cooking_count = fields.Integer(compute='_compute_cooking_count')

    @api.constrains('product_tmpl_id', 'product_id', 'recipe_version', 'company_id')
    def _check_recipe_version_unique(self):
        # In Python: product_id and company_id are often empty, and SQL
        # UNIQUE treats every NULL as different.
        for bom in self.filtered('is_kitchen_recipe'):
            if self.search_count([
                ('id', '!=', bom.id),
                ('product_tmpl_id', '=', bom.product_tmpl_id.id),
                ('product_id', '=', bom.product_id.id),
                ('company_id', '=', bom.company_id.id),
                ('recipe_version', '=', bom.recipe_version),
            ]):
                raise ValidationError(_(
                    '%(item)s already has a recipe version %(version)s.',
                    item=bom.product_tmpl_id.display_name, version=bom.recipe_version,
                ))

    @api.depends('product_tmpl_id.kitchen_item_type')
    def _compute_is_kitchen_recipe(self):
        for bom in self:
            bom.is_kitchen_recipe = bom.product_tmpl_id.kitchen_item_type in ('semi', 'dish')

    @api.depends('product_qty', 'bom_line_ids.product_qty',
                 'bom_line_ids.product_id.standard_price')
    def _compute_recipe_cost(self):
        for bom in self:
            cost = 0.0
            for line in bom.bom_line_ids:
                qty = line.product_uom_id._compute_quantity(line.product_qty, line.product_id.uom_id)
                cost += qty * line.product_id.standard_price
            bom.recipe_cost = cost
            bom.portion_cost = cost / bom.product_qty if bom.product_qty else 0.0

    def _compute_cooking_count(self):
        counts = dict(self.env['kitchen.cooking']._read_group(
            [('bom_id', 'in', self.ids)], ['bom_id'], ['__count'],
        ))
        for bom in self:
            bom.cooking_count = counts.get(bom, 0)

    @api.constrains('expected_wastage')
    def _check_expected_wastage(self):
        for bom in self:
            if not 0 <= bom.expected_wastage < 100:
                raise ValidationError(_('Expected wastage must be between 0 and 100%.'))

    # ------------------------------------------------------------------
    # Version lock
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        templates = self.env['product.template'].browse(
            [v['product_tmpl_id'] for v in vals_list if v.get('product_tmpl_id')])
        for vals in vals_list:
            template = templates.filtered(lambda t: t.id == vals.get('product_tmpl_id'))
            if template.kitchen_item_type:
                vals['type'] = template._kitchen_recipe_type()
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.context.get('kitchen_recipe_unlock') and LOCKED_FIELDS & set(vals):
            locked = self.filtered(lambda b: b.recipe_state == 'approved')
            if locked:
                raise UserError(_(
                    'Recipe %(recipe)s is approved and cannot be changed. '
                    'Use "New Version" to change the recipe.',
                    recipe=locked[0].display_name,
                ))
        return super().write(vals)

    def unlink(self):
        if self.filtered('cooking_count'):
            raise UserError(_('A recipe used by Cooking Entries cannot be deleted; archive it instead.'))
        return super().unlink()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _kitchen_can_approve(self):
        """Who approves these recipes; other departments' modules extend it."""
        return self.env.user.has_group('santhigiri_kitchen.group_kitchen_manager')

    def action_recipe_approve(self):
        if not self._kitchen_can_approve():
            raise UserError(_('Only a Kitchen Manager can approve recipes.'))
        for bom in self:
            if not bom.bom_line_ids:
                raise UserError(_('Add the ingredients before approving %s.', bom.display_name))
            if bom.product_qty <= 0:
                raise UserError(_('Set the standard yield of %s.', bom.display_name))
        self.write({
            'recipe_state': 'approved',
            'approved_by_id': self.env.user.id,
            'approved_on': fields.Date.context_today(self),
        })

    def action_recipe_reset_draft(self):
        for bom in self:
            if bom.cooking_count:
                raise UserError(_(
                    '%s has already been cooked with. Use "New Version" instead.',
                    bom.display_name,
                ))
        self.write({'recipe_state': 'draft', 'approved_by_id': False, 'approved_on': False})

    def action_recipe_new_version(self):
        self.ensure_one()
        last = self.search([
            ('product_tmpl_id', '=', self.product_tmpl_id.id),
            ('product_id', '=', self.product_id.id),
            ('company_id', '=', self.company_id.id),
        ], order='recipe_version desc', limit=1)
        new = self.copy({'recipe_version': (last.recipe_version or 0) + 1})
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mrp.bom',
            'res_id': new.id,
            'view_mode': 'form',
            'views': [(self.env.ref('santhigiri_kitchen.mrp_bom_view_form_kitchen').id, 'form')],
            'target': 'current',
        }

    def action_view_cookings(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('santhigiri_kitchen.action_kitchen_cooking')
        action['domain'] = [('bom_id', '=', self.id)]
        action['context'] = {}
        return action

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    @api.model
    @api.model
    def _bom_find(self, products, picking_type=None, company_id=False, bom_type=False):
        """Kitchen items use the approved recipe version in force today, never
        a draft or a superseded one - also when a sale explodes a Kit."""
        result = super()._bom_find(products, picking_type=picking_type, company_id=company_id, bom_type=bom_type)
        kitchen = products.filtered(lambda p: p.kitchen_item_type in ('semi', 'dish'))
        if kitchen:
            company = self.env['res.company'].browse(
                company_id or self.env.context.get('company_id')) or self.env.company
            today = fields.Date.context_today(self)
            for product in kitchen:
                recipe_type = product.product_tmpl_id._kitchen_recipe_type()
                if bom_type and bom_type != recipe_type:
                    result.pop(product, None)
                    continue
                recipe = self._kitchen_recipe_for(product, today, company, recipe_type=recipe_type)
                if recipe:
                    result[product] = recipe
                else:
                    result.pop(product, None)
        return result

    def _kitchen_recipe_for(self, product, date, company, recipe_type='normal'):
        """The approved recipe version in force for ``product`` on ``date``."""
        return self.search([
            '|', ('product_id', '=', product.id),
                 '&', ('product_id', '=', False), ('product_tmpl_id', '=', product.product_tmpl_id.id),
            ('type', '=', recipe_type),
            ('recipe_state', '=', 'approved'),
            ('company_id', 'in', [company.id, False]),
            '|', ('effective_date', '=', False), ('effective_date', '<=', date),
        ], order='effective_date desc, recipe_version desc, id desc', limit=1)


class MrpBomLine(models.Model):
    _inherit = 'mrp.bom.line'

    @api.model_create_multi
    def create(self, vals_list):
        boms = self.env['mrp.bom'].browse([v['bom_id'] for v in vals_list if v.get('bom_id')])
        self._kitchen_check_unlocked(boms)
        return super().create(vals_list)

    def write(self, vals):
        self._kitchen_check_unlocked(self.bom_id)
        return super().write(vals)

    def unlink(self):
        self._kitchen_check_unlocked(self.bom_id)
        return super().unlink()

    def _kitchen_check_unlocked(self, boms):
        if self.env.context.get('kitchen_recipe_unlock'):
            return
        locked = boms.filtered(lambda b: b.recipe_state == 'approved')
        if locked:
            raise UserError(_(
                'Recipe %(recipe)s is approved and cannot be changed. '
                'Use "New Version" to change the recipe.',
                recipe=locked[0].display_name,
            ))
