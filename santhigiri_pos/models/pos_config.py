# -*- coding: utf-8 -*-
from odoo import fields, models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    control_discount_limit = fields.Float(
        string='Discount Without Reason (%)', default=0.0,
        help='Line discounts above this need a reason at Payment. 0: every discount needs one. '
             'Complimentary items (100%) and changed prices always need a reason.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pos_control_discount_limit = fields.Float(related='pos_config_id.control_discount_limit',
                                              readonly=False)
