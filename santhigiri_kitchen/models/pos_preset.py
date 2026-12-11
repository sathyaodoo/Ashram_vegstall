# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PosPreset(models.Model):
    """Order Type at the restaurant counter: Dine In, Takeaway, Swiggy,
    Zomato. Odoo calls them Presets."""
    _inherit = 'pos.preset'

    kitchen_parcel = fields.Boolean(
        string='Add Parcel Charges',
        help='Each dish adds its Parcel Charge to the bill, on one '
             '"Parcel Charges" line.',
    )
    kitchen_online = fields.Boolean(
        string='Online Order',
        help='Swiggy / Zomato: the cashier types the platform\'s order number, '
             'shown on the kitchen ticket and the receipt.',
    )
    kitchen_status_board = fields.Boolean(
        string='Show on Order Status Screen',
        help='The token appears on the pickup counter screen as Preparing, '
             'then Ready to collect, until it is picked up.',
    )
    kitchen_partner_id = fields.Many2one(
        'res.partner', string='Customer',
        help='Put on every order of this type, e.g. Swiggy: the bill is '
             'owed by Swiggy until their payout.',
    )
    kitchen_payment_method_ids = fields.Many2many(
        'pos.payment.method', 'pos_preset_kitchen_payment_method_rel', 'preset_id', 'method_id',
        string='Payment Methods',
        help='Only these methods are offered at Payment for this order type. '
             'They are not offered for the other order types.',
    )

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + [
            'kitchen_parcel', 'kitchen_online', 'kitchen_status_board',
            'kitchen_partner_id', 'kitchen_payment_method_ids',
        ]
