# -*- coding: utf-8 -*-
"""Price lists by customer type (BRS 6.5)."""
from odoo import api, fields, models

from odoo.addons.santhigiri_masters.models.res_partner import CUSTOMER_TYPES


class ProductPricelist(models.Model):
    _inherit = 'product.pricelist'

    customer_type = fields.Selection(
        CUSTOMER_TYPES, string='For Customer Type',
        help='Used for customers of this type that have no price list of their own.',
    )

    @api.model
    def _get_partner_pricelist_multi_search_domain_hook(self, company_id):
        # A customer-type price list is never the fallback for everyone else.
        return [*super()._get_partner_pricelist_multi_search_domain_hook(company_id), ('customer_type', '=', False)]

    @api.model
    def _get_partner_pricelist_multi(self, partner_ids):
        result = super()._get_partner_pricelist_multi(partner_ids)
        if not self.env['res.groups']._is_feature_enabled('product.group_product_pricelist'):
            return result
        company_id = self.env.company.id
        by_type = {}
        for pricelist in self.search([('customer_type', '!=', False), ('active', '=', True),
                                      ('company_id', 'in', [company_id, False])]):
            by_type.setdefault(pricelist.customer_type, pricelist)
        if not by_type:
            return result
        partners = self.env['res.partner'].with_context(active_test=False).browse(partner_ids)
        for partner in partners:
            commercial = partner.commercial_partner_id
            pricelist = by_type.get(commercial.customer_type)
            if pricelist and not commercial.specific_property_product_pricelist:
                result[partner.id] = pricelist
        return result
