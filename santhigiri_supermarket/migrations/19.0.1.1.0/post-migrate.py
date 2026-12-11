# -*- coding: utf-8 -*-
"""Latest Cost becomes a stored, editable value: keep what it showed
(latest batch, last purchase, item cost) and work out the margins from
today's rates. No rate changes."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {'tracking_disable': True})
    env['product.template']._supermarket_init_costs()
