# -*- coding: utf-8 -*-
from odoo import fields, models


class ReportPosOrder(models.Model):
    _inherit = 'report.pos.order'

    preset_id = fields.Many2one('pos.preset', string='Order Type', readonly=True)

    def _select(self):
        return super()._select() + ',\n                s.preset_id AS preset_id\n'
