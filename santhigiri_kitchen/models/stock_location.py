# -*- coding: utf-8 -*-
from odoo import fields, models

KITCHEN_ROLES = [
    ('preparation', 'Preparation'),
    ('ready', 'Ready Food'),
    ('waste', 'Kitchen Wastage'),
    ('ashram', 'Ashram Consumption'),
]


class StockLocation(models.Model):
    _inherit = 'stock.location'

    kitchen_role = fields.Selection(
        selection=KITCHEN_ROLES,
        string='Kitchen Role',
        help='Preparation: a department that cooks (Kitchen, Juice) - its '
             'stock holds the raw materials and semi-finished items.\n'
             'Ready Food: where cooked dishes are kept until they are sold.\n'
             'Kitchen Wastage / Ashram Consumption: where leftovers go at '
             'the end-of-day close.',
    )
