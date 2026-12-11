# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    control_require_reference = fields.Boolean(
        string='Ask Reference',
        help='The cashier types the settlement reference (card slip / UPI reference) '
             'before the order is validated, for reconciliation.')

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ['control_require_reference']
