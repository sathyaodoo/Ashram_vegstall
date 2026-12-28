# -*- coding: utf-8 -*-
"""Wastage Reasons: the master list behind every wastage entry (Stores and
Supermarket wastage, Kitchen day close), so losses can be explained and
reported by reason. Built on Odoo's scrap reason tags."""
from odoo import api, fields, models


class StockScrapReasonTag(models.Model):
    _inherit = 'stock.scrap.reason.tag'

    active = fields.Boolean(default=True, help='Archive a reason to stop it being offered; '
                                               'past wastage keeps it.')
    description = fields.Char(string='Description', translate=True,
                              help='When to use this reason, shown to whoever records the wastage.')
    scrap_count = fields.Integer(string='Wastage Entries', compute='_compute_scrap_count')

    def _compute_scrap_count(self):
        counts = dict(self.env['stock.scrap']._read_group(
            [('scrap_reason_tag_ids', 'in', self.ids)], ['scrap_reason_tag_ids'], ['__count']))
        for tag in self:
            tag.scrap_count = counts.get(tag, 0)

    def action_view_wastage(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('santhigiri_stores.action_stores_wastage')
        action['domain'] = [('scrap_reason_tag_ids', 'in', self.ids)]
        action['context'] = {}
        return action
