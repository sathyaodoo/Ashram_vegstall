# -*- coding: utf-8 -*-
from odoo import api, models


class MrpBom(models.Model):
    _inherit = 'mrp.bom'

    @api.depends('product_tmpl_id.kitchen_item_type')
    def _compute_is_kitchen_recipe(self):
        super()._compute_is_kitchen_recipe()
        for bom in self.filtered(lambda b: b.product_tmpl_id.kitchen_item_type == 'bakery'):
            bom.is_kitchen_recipe = True

    def _kitchen_can_approve(self):
        """The Bakery Manager approves bakery recipes."""
        if all(bom.product_tmpl_id.kitchen_item_type == 'bakery' for bom in self) and \
                self.env.user.has_group('santhigiri_bakery.group_bakery_manager'):
            return True
        return super()._kitchen_can_approve()
