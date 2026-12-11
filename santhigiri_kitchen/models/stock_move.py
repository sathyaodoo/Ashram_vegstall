# -*- coding: utf-8 -*-
from odoo import models


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _prepare_phantom_move_values(self, bom_line, product_qty, quantity_done):
        """A Made to Order dish sold from Ready Food takes its ingredients
        from the station that prepares it (Kitchen or Juice Counter)."""
        vals = super()._prepare_phantom_move_values(bom_line, product_qty, quantity_done)
        dish = self.product_id
        if dish.product_tmpl_id._kitchen_is_made_to_order() and self.location_id.kitchen_role == 'ready':
            station = self.company_id._kitchen_department_for_station(dish.kitchen_station)
            if station:
                vals['location_id'] = station.id
        return vals

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        # Cooking, issues to the kitchen and sales all change what the
        # restaurant POS can still sell.
        touched = moves.filtered(lambda m: m.location_id.kitchen_role or m.location_dest_id.kitchen_role)
        if touched:
            self.env['pos.config']._kitchen_notify_availability(touched.company_id)
        return moves
