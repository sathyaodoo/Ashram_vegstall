# -*- coding: utf-8 -*-
from odoo import fields, models


class MastersVendorBlock(models.TransientModel):
    _name = 'masters.vendor.block'
    _description = 'Block Vendor'

    partner_id = fields.Many2one('res.partner', required=True)
    reason = fields.Char(required=True)

    def action_block(self):
        self.partner_id.action_vendor_block(self.reason)
        return {'type': 'ir.actions.act_window_close'}
