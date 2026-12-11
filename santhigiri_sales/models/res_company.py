# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    sales_discount_limit = fields.Float(
        string='Discount Without Approval (%)', default=10.0,
        help='A Sales Order line discount (Disc.%) above this needs a Sales Manager\'s approval before the order is confirmed.',
    )
