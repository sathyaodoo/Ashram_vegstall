# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models


class KitchenCooking(models.Model):
    _inherit = 'kitchen.cooking'

    product_id = fields.Many2one(
        domain="['|', ('kitchen_item_type', 'in', ('semi', 'bakery')), "
               "'&', ('kitchen_item_type', '=', 'dish'), ('dish_preparation', '=', 'batch')]",
    )
    lot_id = fields.Many2one('stock.lot', string='Batch', readonly=True, copy=False,
                             help='The batch this baking produced, with its expiry date.')
    expiration_date = fields.Datetime(related='lot_id.expiration_date', string='Expiry')

    @api.depends('product_id', 'department_id', 'company_id')
    def _compute_output_location_id(self):
        """Baked items stay in the Bakery until they are sent on."""
        super()._compute_output_location_id()
        for cooking in self.filtered(lambda c: c.kitchen_item_type == 'bakery'):
            cooking.output_location_id = cooking.department_id

    def _kitchen_before_done(self, production):
        """A batch-tracked item (bread, cakes) gets one batch per baking,
        named after the entry, expiring after the item's shelf life."""
        result = super()._kitchen_before_done(production)
        product = self.product_id
        if product.tracking == 'lot' and not production.lot_producing_ids:
            vals = {'name': self.name, 'product_id': product.id, 'company_id': self.company_id.id}
            if product.use_expiration_date:
                vals['expiration_date'] = self.env['stock.move']._stores_end_of_day(
                    fields.Date.context_today(self) + timedelta(days=product.expiration_time))
            lot = self.env['stock.lot'].sudo().create(vals)
            production.lot_producing_ids = lot
            self.lot_id = lot
        return result
