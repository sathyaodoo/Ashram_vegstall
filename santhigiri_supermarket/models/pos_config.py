# -*- coding: utf-8 -*-
from odoo import fields, models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    is_supermarket_pos = fields.Boolean(
        string='Supermarket Counter',
        help='The Supermarket billing counter: sells from Supermarket stock, '
             'scans packed and weighed items, picks batches by expiry.',
    )
