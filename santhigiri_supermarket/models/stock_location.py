# -*- coding: utf-8 -*-
from odoo import api, fields, models


class StockLocation(models.Model):
    _inherit = 'stock.location'

    is_supermarket = fields.Boolean(
        string='Supermarket Stock',
        help='The Supermarket\'s shelves and store room: what the Supermarket app shows.',
    )


class StoresItemLedger(models.AbstractModel):
    _inherit = 'stores.item.ledger'

    @api.model
    def _stores_locations(self):
        """Supermarket staff see the Supermarket's stock without being
        listed as its department users."""
        locations = super()._stores_locations()
        if self.env.user.has_group('santhigiri_supermarket.group_supermarket_user'):
            locations |= self.env['stock.location'].search([
                ('is_supermarket', '=', True), ('company_id', 'in', self.env.companies.ids),
            ])
        return locations
