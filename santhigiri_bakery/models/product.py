# -*- coding: utf-8 -*-
from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    kitchen_item_type = fields.Selection(
        selection_add=[('bakery', 'Bakery Item')],
        ondelete={'bakery': 'set null'},
        help='Raw Material: bought and issued to the kitchen.\n'
             'Semi-finished: cooked in the kitchen and used in other recipes.\n'
             'Dish: what the restaurant sells.\n'
             'Bakery Item: baked in the Bakery and sold at the Supermarket.',
    )
