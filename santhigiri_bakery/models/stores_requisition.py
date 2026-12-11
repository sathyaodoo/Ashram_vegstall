# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import ValidationError


class StoresRequisitionLine(models.Model):
    _inherit = 'stores.requisition.line'

    product_id = fields.Many2one(
        domain="[('is_storable', '=', True), ('kitchen_item_type', 'not in', ('semi', 'dish', 'bakery'))]",
    )

    def _check_department_allows_product(self):
        for line in self:
            if line.product_id.kitchen_item_type == 'bakery':
                raise ValidationError(_(
                    '%(product)s is baked in the Bakery, not issued by the Stores. '
                    'Requisition its ingredients instead.', product=line.product_id.display_name,
                ))
        return super()._check_department_allows_product()
