# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    control_discount_limit = fields.Float(
        string='Discount Without Reason (%)', default=0.0,
        help='Line discounts above this need a reason at Payment. 0: every discount needs one. '
             'Complimentary items (100%) and changed prices always need a reason.')
    advance_product_id = fields.Many2one(
        'product.product', string='Advance Payment Item', compute='_compute_advance_product_id',
        help='Bill line of advance orders: the advance taken at booking, and taken off at delivery.')

    def _compute_advance_product_id(self):
        self.advance_product_id = self._advance_product()

    @api.model
    def _advance_product(self):
        return self.env.ref('santhigiri_pos.product_advance_payment', raise_if_not_found=False) \
            or self.env['product.product']

    def _get_special_products(self):
        # Loaded in the POS but kept off the product grid, like the tip.
        return super()._get_special_products() | self.env['pos.config']._advance_product()

    @api.model
    def _advance_setup(self, companies=None):
        """Advances are a liability until delivery: give the Advance Payment
        item an *Advance from Customers* account in each company with a chart
        of accounts. Kept as is when already set.

        Branches share their main company's chart (account codes are unique
        across it), so the account is made once, on the main company, and
        the main company and every branch use it."""
        product = self._advance_product().sudo()
        if not product:
            return
        Account = self.env['account.account'].sudo()
        Company = self.env['res.company'].sudo()
        companies = companies or Company.search([])
        for root in companies.sudo().root_id:
            if not root.chart_template:
                continue
            family = Company.search([('id', 'child_of', root.id)])
            to_set = family.filtered(
                lambda c: not product.with_company(c).property_account_income_id)
            if not to_set:
                continue
            # Owned by the main company, so every branch can use it.
            account = Account.with_company(root).search([
                *Account._check_company_domain(root),
                ('name', '=', 'Advance from Customers'),
            ], limit=1)
            if not account:
                # Next to the other current liabilities of the Indian chart;
                # free across the main company and all its branches.
                code = 112460
                while Account.with_company(root).with_context(active_test=False).search_count([
                        ('company_ids', 'in', family.ids), ('code', '=', str(code))]):
                    code += 1
                account = Account.with_company(root).create({
                    'name': _('Advance from Customers'),
                    'code': str(code),
                    'account_type': 'liability_current',
                    'company_ids': [fields.Command.set(root.ids)],
                })
            for company in to_set:
                product_c = product.with_company(company)
                product_c.property_account_income_id = account
                product_c.property_account_expense_id = account


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pos_control_discount_limit = fields.Float(related='pos_config_id.control_discount_limit',
                                              readonly=False)
