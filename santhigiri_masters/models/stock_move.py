# -*- coding: utf-8 -*-
from odoo import api, fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    masters_short_qty = fields.Float(
        string='Short Qty', digits='Product Unit', compute='_compute_masters_short_qty', store=True,
        help='Ordered on this receipt but neither received nor rejected (vendor delivered less).',
    )

    @api.depends('state', 'quantity', 'stores_rejected_qty', 'product_uom_qty', 'picking_code')
    def _compute_masters_short_qty(self):
        for move in self:
            short = 0.0
            if move.state == 'done' and move.picking_code == 'incoming' and move.purchase_line_id:
                short = max(move.product_uom_qty - move.quantity - move.stores_rejected_qty, 0.0)
            move.masters_short_qty = short
