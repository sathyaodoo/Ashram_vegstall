# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import ValidationError

# Semi-finished items and dishes are cooked in the kitchen: the Stores
# never hold them, so a department cannot requisition them.
COOKED_ITEM_TYPES = ('semi', 'dish')


class StoresRequisitionLine(models.Model):
    _inherit = 'stores.requisition.line'

    product_id = fields.Many2one(
        domain="[('is_storable', '=', True), ('kitchen_item_type', 'not in', %r)]" % (COOKED_ITEM_TYPES,),
    )

    def _check_department_allows_product(self):
        for line in self:
            if line.product_id.kitchen_item_type in COOKED_ITEM_TYPES:
                raise ValidationError(_(
                    '%(product)s is cooked in the kitchen, not issued by the '
                    'Stores. Requisition its raw materials instead.',
                    product=line.product_id.display_name,
                ))
        return super()._check_department_allows_product()
