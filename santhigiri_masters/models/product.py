# -*- coding: utf-8 -*-
"""Item master (BRS 4.4, 4.6): last purchase price, storage condition,
duplicate checks and the history of changes to the key fields."""
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

STORAGE_CONDITIONS = [
    ('ambient', 'Ambient'),
    ('chilled', 'Chilled'),
    ('frozen', 'Frozen'),
]


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    # Audit history: these changes are logged on the item.
    name = fields.Char(tracking=True)
    list_price = fields.Float(tracking=True)
    categ_id = fields.Many2one(tracking=True)
    uom_id = fields.Many2one(tracking=True)
    taxes_id = fields.Many2many(tracking=True)
    supplier_taxes_id = fields.Many2many(tracking=True)
    l10n_in_hsn_code = fields.Char(tracking=True)
    sale_ok = fields.Boolean(tracking=True)
    purchase_ok = fields.Boolean(tracking=True)
    active = fields.Boolean(tracking=True)

    storage_condition = fields.Selection(STORAGE_CONDITIONS, string='Storage Condition', tracking=True,
                                         help='How the item is kept in the store.')
    last_purchase_price = fields.Float(
        string='Last Purchase Price', digits='Product Price', compute='_compute_last_purchase',
        help='Price per unit (item unit) on the latest confirmed Purchase Order.',
    )
    last_purchase_date = fields.Datetime(string='Last Purchased On', compute='_compute_last_purchase')
    last_purchase_partner_id = fields.Many2one('res.partner', string='Last Vendor', compute='_compute_last_purchase')

    def _compute_last_purchase(self):
        Line = self.env['purchase.order.line'].sudo()
        for template in self:
            line = Line.search([
                ('product_id', 'in', template.product_variant_ids.ids),
                ('order_id.state', 'in', ('purchase', 'done')),
                ('order_id.company_id', 'in', [self.env.company.id, False]),
            ], order='date_approve desc, id desc', limit=1) if template.id else Line
            template.last_purchase_price = line.product_uom_id._compute_price(line.price_unit, template.uom_id) \
                if line else 0.0
            template.last_purchase_date = line.order_id.date_approve
            template.last_purchase_partner_id = line.order_id.partner_id.commercial_partner_id

    @api.onchange('name')
    def _onchange_masters_duplicate_name(self):
        if not self.name or len(self.name.strip()) < 3:
            return
        domain = [('name', '=ilike', self.name.strip()),
                  ('company_id', 'in', [(self.company_id or self.env.company).id, False])]
        if self._origin.id:
            domain.append(('id', '!=', self._origin.id))
        other = self.sudo().search(domain, limit=1)
        if other:
            return {'warning': {
                'title': _('Possible duplicate'),
                'message': _('An item called "%(name)s" already exists (%(category)s). '
                             'Use it instead of creating a new one?',
                             name=other.display_name, category=other.categ_id.display_name),
            }}


class ProductProduct(models.Model):
    _inherit = 'product.product'

    @api.constrains('default_code', 'company_id')
    def _check_masters_default_code(self):
        for product in self.filtered('default_code'):
            other = self.sudo().search([
                ('default_code', '=', product.default_code), ('id', '!=', product.id),
                ('company_id', 'in', [product.company_id.id, False]) if product.company_id else (1, '=', 1),
            ], limit=1)
            if other:
                raise ValidationError(_('Internal Reference %(code)s is already used by %(other)s.',
                                        code=product.default_code, other=other.display_name))
