# -*- coding: utf-8 -*-
"""MRP per batch.

The same item (same barcode) can be on the shelf in two batches with
different MRPs printed on the pack, and a different selling rate. The MRP
is typed on the receipt line and kept on the batch. At the counter, when
the batches in stock differ in MRP or rate, the cashier taps the MRP
printed on the pack; the line is billed at that batch's rate (never above
its MRP) and the stock is taken from that batch.
"""
from collections import defaultdict

from odoo import api, fields, models
from odoo.tools import float_compare


def _price_unit_from_incl(product, amount):
    """A GST-inclusive amount (MRP, rate on the pack) in the item's sale price terms."""
    taxes = product.taxes_id._filter_taxes_by_company(product.env.company)
    if not taxes or all(taxes.mapped('price_include')):
        return amount
    percent = sum(t.amount for t in taxes if t.amount_type == 'percent' and not t.price_include)
    return amount / (1 + percent / 100.0)


class StockLot(models.Model):
    _inherit = 'stock.lot'

    supermarket_mrp = fields.Float(
        string='MRP', digits='Product Price', copy=False,
        help='MRP printed on the packs of this batch (GST included). '
             'Empty: the item\'s MRP.')
    supermarket_sale_price = fields.Float(
        string='Batch Selling Rate', digits='Product Price', copy=False,
        help='Selling rate of this batch with GST, if it differs from the item\'s rate. '
             'Empty: the item\'s rate. Never above the batch MRP.')

    def _supermarket_effective_mrp(self):
        self.ensure_one()
        return self.supermarket_mrp or self.product_id.product_tmpl_id.supermarket_mrp


class StockMove(models.Model):
    _inherit = 'stock.move'

    supermarket_mrp = fields.Float(
        string='MRP', digits='Product Price', copy=False,
        compute='_compute_supermarket_mrp', store=True, readonly=False,
        help='MRP printed on the packs received (GST included); kept on the batch.')

    @api.depends('product_id', 'picking_type_id')
    def _compute_supermarket_mrp(self):
        for move in self:
            if not move.supermarket_mrp and move.picking_code == 'incoming':
                move.supermarket_mrp = move.product_id.product_tmpl_id.supermarket_mrp

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        moves.filtered(lambda m: m.state == 'done' and m.picking_code == 'incoming'
                       and m.supermarket_mrp)._supermarket_keep_batch_mrp()
        return moves

    def _supermarket_keep_batch_mrp(self):
        for move in self:
            lots = move.move_line_ids.lot_id.filtered(lambda l: not l.supermarket_mrp)
            if lots:
                lots.sudo().write({'supermarket_mrp': move.supermarket_mrp})
            template = move.product_id.product_tmpl_id.sudo().with_company(move.company_id)
            # A new batch at a higher MRP: the item's MRP (and the cap on its rates) follows.
            if template.supermarket_mrp and float_compare(
                    move.supermarket_mrp, template.supermarket_mrp, precision_digits=2) > 0:
                template.supermarket_mrp = move.supermarket_mrp
                template._supermarket_reprice({'retail', 'wholesale', 'shop'})

    def _add_mls_related_to_order(self, related_order_lines, are_qties_done=True):
        """Lines billed from a chosen batch: the stock is taken from that batch."""
        result = super()._add_mls_related_to_order(related_order_lines, are_qties_done)
        pinned = related_order_lines.filtered('supermarket_lot_ref')
        if not pinned or not are_qties_done:
            return result
        Lot = self.env['stock.lot'].sudo()
        for move in self.filtered(lambda m: m.product_id.tracking == 'lot'):
            wanted = defaultdict(float)
            for line in pinned.filtered(lambda l: l.product_id == move.product_id):
                lot = Lot.browse(line.supermarket_lot_ref).exists()
                if lot and lot.product_id == move.product_id:
                    wanted[lot] += abs(line.qty)
            if not wanted:
                continue
            # The chosen batches first; the rest as already picked (nearest expiry).
            plan = defaultdict(float, wanted)
            locations = {}
            rest = move.product_qty - sum(wanted.values())
            for ml in move.move_line_ids:
                if ml.lot_id:
                    locations.setdefault(ml.lot_id, ml.location_id)
                if rest > 0 and ml.lot_id:
                    take = min(ml.quantity, rest)
                    plan[ml.lot_id] += take
                    rest -= take
            vals = []
            for lot, qty in plan.items():
                if move.product_uom.is_zero(qty):
                    continue
                location = locations.get(lot)
                if not location:
                    quant = self.env['stock.quant'].sudo().search([
                        ('product_id', '=', move.product_id.id), ('lot_id', '=', lot.id),
                        ('location_id', 'child_of', move.location_id.id), ('quantity', '>', 0),
                    ], order='quantity desc', limit=1)
                    location = quant.location_id or move.location_id
                vals.append(dict(move._prepare_move_line_vals(quantity=qty), lot_id=lot.id,
                                 location_id=location.id))
            if rest > 0:
                vals.append(move._prepare_move_line_vals(quantity=rest))
            move.move_line_ids.unlink()
            self.env['stock.move.line'].create(vals)
        return result


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    supermarket_lot_ref = fields.Integer(string='Batch (id)', readonly=True,
                                         help='Batch the cashier picked by its MRP.')
    supermarket_mrp = fields.Float(string='Batch MRP', digits='Product Price', readonly=True)

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ['supermarket_lot_ref', 'supermarket_mrp']


class ProductProduct(models.Model):
    _inherit = 'product.product'

    @api.model
    def supermarket_pos_batches(self, product_id, config_id):
        """Batches of an item in stock at the counter, by MRP and rate.

        Each choice: the MRP and rate (GST included) for the popup, the cap
        and the batch rate in sale price terms for the line, the quantity in
        stock and the batch to take it from (nearest expiry first).
        """
        product = self.browse(product_id).exists()
        config = self.env['pos.config'].browse(config_id).exists()
        if not product or product.tracking != 'lot' or not config:
            return []
        location = config.picking_type_id.default_location_src_id
        now = fields.Datetime.now()
        quants = self.env['stock.quant'].sudo().search([
            ('product_id', '=', product.id), ('lot_id', '!=', False),
            ('location_id', 'child_of', location.id), ('quantity', '>', 0),
        ])
        stock = defaultdict(float)
        for quant in quants:
            if quant.lot_id.expiration_date and quant.lot_id.expiration_date < now:
                continue  # expired batches are never sold
            stock[quant.lot_id] += quant.quantity
        template = product.product_tmpl_id
        rate_incl = template.list_price
        taxes = template.taxes_id._filter_taxes_by_company(self.env.company)
        if taxes and not all(taxes.mapped('price_include')):
            rate_incl = taxes.compute_all(template.list_price, currency=template.currency_id)['total_included']
        groups = {}
        for lot in sorted(stock, key=lambda l: (l.expiration_date or now, l.id)):
            mrp = lot._supermarket_effective_mrp()
            sells = lot.supermarket_sale_price or rate_incl
            if mrp and sells > mrp:
                sells = mrp
            key = (round(mrp, 2), round(sells, 2))
            group = groups.get(key)
            if not group:
                group = groups[key] = {
                    'mrp': mrp,
                    'sells': sells,
                    'cap_unit': _price_unit_from_incl(product, mrp) if mrp else False,
                    'override_unit': _price_unit_from_incl(product, lot.supermarket_sale_price)
                    if lot.supermarket_sale_price else False,
                    'qty': 0.0,
                    'lot_id': lot.id,
                    'lot_name': lot.name,
                    'expiry': fields.Date.to_string(lot.expiration_date.date()) if lot.expiration_date else False,
                }
            group['qty'] += stock[lot]
        return sorted(groups.values(), key=lambda g: (g['mrp'], g['sells']))
