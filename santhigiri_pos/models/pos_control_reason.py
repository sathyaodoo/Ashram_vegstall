# -*- coding: utf-8 -*-
from odoo import api, fields, models

CONTROL_TYPES = [
    ('discount', 'Discount'),
    ('complimentary', 'Complimentary'),
    ('price', 'Price Override'),
    ('refund', 'Refund'),
    ('void', 'Void / Cancellation'),
]


class PosControlReason(models.Model):
    _name = 'pos.control.reason'
    _description = 'POS Control Reason'
    _inherit = ['pos.load.mixin']
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string='Company',
                                 help='Empty: offered at the counters of every company.')
    for_discount = fields.Boolean(string='Discount', default=True)
    for_complimentary = fields.Boolean(string='Complimentary', default=True)
    for_price = fields.Boolean(string='Price Override', default=True)
    for_refund = fields.Boolean(string='Refund', default=True)
    for_void = fields.Boolean(string='Void / Cancellation', default=True)
    note_required = fields.Boolean(
        string='Note Required',
        help='The cashier must also type a note (e.g. "Other").')

    @api.model
    def _load_pos_data_domain(self, data, config):
        return [('company_id', 'in', [False, config.company_id.id])]

    @api.model
    def _load_pos_data_fields(self, config):
        return ['id', 'name', 'sequence', 'note_required', 'for_discount', 'for_complimentary',
                'for_price', 'for_refund', 'for_void']
