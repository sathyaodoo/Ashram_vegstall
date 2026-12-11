# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    sales_discount_limit = fields.Float(related='company_id.sales_discount_limit', readonly=False)
