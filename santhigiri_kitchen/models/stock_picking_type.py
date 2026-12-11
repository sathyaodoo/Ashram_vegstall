# -*- coding: utf-8 -*-
from odoo import fields, models


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    is_kitchen_cooking = fields.Boolean(
        string='Kitchen Cooking',
        help='The manufacturing operation type Cooking Entries post their '
             'orders on.',
    )
    is_kitchen_restaurant = fields.Boolean(
        string='Restaurant Orders',
        help='The delivery type restaurant POS orders post on: dishes leave '
             'Ready Food, Made to Order ingredients leave their station.',
    )
