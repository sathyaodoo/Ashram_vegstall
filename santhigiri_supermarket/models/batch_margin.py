# -*- coding: utf-8 -*-
"""Batch costing for fresh produce (and any batch-tracked item): each batch
keeps the date and rate it was bought at, the selling rate is revised day by
day with a history, and the Batch Margin report compares what each batch
sold for against what it cost - however many days later it was sold.
"""
from collections import defaultdict

from odoo import _, api, fields, models

#: Where a batch comes from when it is bought (or counted in as opening stock).
INCOMING_USAGES = ('supplier', 'inventory')


class StockLot(models.Model):
    _inherit = 'stock.lot'

    supermarket_purchase_date = fields.Date(
        string='Purchased On', readonly=True, copy=False,
        help='Date the batch was received, locked at the receipt.',
    )
    supermarket_purchase_rate = fields.Float(
        string='Purchase Rate', digits='Product Price', readonly=True, copy=False,
        help='Cost per unit (per kg for weighed items) the batch was bought at, '
             'locked at the receipt. Margins are worked out against it.',
    )

    def _supermarket_lock_cost(self, move_line):
        """First receipt of the batch: lock its date and rate."""
        for lot in self.filtered(lambda l: not l.supermarket_purchase_date):
            move = move_line.move_id
            if move.purchase_line_id:
                rate = move.purchase_line_id.with_context(conversion_date=move.date)._get_stock_move_price_unit()
            else:
                rate = move.price_unit or lot.product_id.with_company(move.company_id).standard_price
            lot.sudo().write({
                'supermarket_purchase_date': fields.Datetime.context_timestamp(lot, move_line.date).date(),
                'supermarket_purchase_rate': rate,
            })

    @api.model
    def _supermarket_backfill_costs(self, company):
        """Batches received before the rate was kept (opening stock)."""
        lines = self.env['stock.move.line'].sudo().search([
            ('state', '=', 'done'), ('company_id', '=', company.id), ('lot_id', '!=', False),
            ('lot_id.supermarket_purchase_date', '=', False),
            ('location_id.usage', 'in', INCOMING_USAGES), ('location_dest_id.usage', '=', 'internal'),
        ], order='date, id')
        for line in lines:
            line.lot_id._supermarket_lock_cost(line)


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        for line in moves.filtered(
            lambda m: m.location_id.usage in INCOMING_USAGES and m.location_dest_id.usage == 'internal'
        ).move_line_ids.filtered('lot_id'):
            line.lot_id._supermarket_lock_cost(line)
        self.env['product.template']._supermarket_set_received_cost(moves.filtered(
            lambda m: m.state == 'done' and m.location_id.usage == 'supplier'
            and m.location_dest_id.usage == 'internal'))
        return moves


class SupermarketRateHistory(models.Model):
    _name = 'supermarket.rate.history'
    _description = 'Selling Rate History'
    _order = 'date desc, id desc'

    product_tmpl_id = fields.Many2one('product.template', string='Item', required=True, ondelete='cascade', index=True)
    date = fields.Datetime(required=True, default=fields.Datetime.now, readonly=True)
    old_rate = fields.Float(string='Old Rate', digits='Product Price', readonly=True)
    new_rate = fields.Float(string='New Rate', digits='Product Price', readonly=True)
    user_id = fields.Many2one('res.users', string='Changed By', default=lambda self: self.env.user, readonly=True)
    uom_id = fields.Many2one(related='product_tmpl_id.uom_id', string='Per')
    company_id = fields.Many2one(related='product_tmpl_id.company_id', store=True)
    currency_id = fields.Many2one(related='product_tmpl_id.currency_id')


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    supermarket_rate_ids = fields.One2many('supermarket.rate.history', 'product_tmpl_id', string='Rate History')
    supermarket_rate_date = fields.Datetime(
        string='Rate Since', compute='_compute_supermarket_rate_date',
        help='When the current selling rate was set.',
    )

    @api.depends('supermarket_rate_ids.date')
    def _compute_supermarket_rate_date(self):
        for template in self:
            template.supermarket_rate_date = template.supermarket_rate_ids[:1].date

    def write(self, vals):
        if 'list_price' not in vals:
            return super().write(vals)
        old = {template.id: template.list_price for template in self}
        result = super().write(vals)
        self.env['supermarket.rate.history'].sudo().create([{
            'product_tmpl_id': template.id, 'old_rate': old[template.id], 'new_rate': template.list_price,
        } for template in self if template.currency_id.compare_amounts(old[template.id], template.list_price)])
        return result


class SupermarketBatchMargin(models.TransientModel):
    _name = 'supermarket.batch.margin'
    _description = 'Batch Margin'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    location_ids = fields.Many2many('stock.location', string='Locations')
    date = fields.Date(string='As On', readonly=True, default=fields.Date.context_today)
    line_ids = fields.One2many('supermarket.batch.margin.line', 'report_id')

    def _rows(self):
        self.ensure_one()
        MoveLine = self.env['stock.move.line'].sudo()
        domain = [('state', '=', 'done'), ('company_id', '=', self.company_id.id), ('lot_id', '!=', False)]
        if self.location_ids:
            lots = MoveLine.search(domain + [
                '|', ('location_id', 'child_of', self.location_ids.ids),
                ('location_dest_id', 'child_of', self.location_ids.ids),
            ]).lot_id
            domain.append(('lot_id', 'in', lots.ids))
        sold_qty, sold_value, last_sale = defaultdict(float), defaultdict(float), {}
        received = defaultdict(float)
        order_prices = {}
        for line in MoveLine.search(domain, order='date, id'):
            src, dest = line.location_id.usage, line.location_dest_id.usage
            lot, qty = line.lot_id, line.quantity_product_uom
            if src in INCOMING_USAGES and dest == 'internal':
                received[lot] += qty
            elif src == 'internal' and dest == 'customer':
                order = line.picking_id.pos_order_id
                key = (order.id, line.product_id.id)
                if key not in order_prices:
                    order_lines = order.lines.filtered(lambda l: l.product_id == line.product_id and l.qty > 0)
                    qty_total = sum(order_lines.mapped('qty'))
                    order_prices[key] = sum(order_lines.mapped('price_subtotal')) / qty_total if qty_total else 0.0
                rate = order_prices[key] or line.product_id.lst_price
                sold_qty[lot] += qty
                sold_value[lot] += qty * rate
                last_sale[lot] = line.date
        today = fields.Date.context_today(self)
        Quant = self.env['stock.quant'].sudo()
        rows = []
        for lot in set(received) | set(sold_qty):
            cost = lot.supermarket_purchase_rate
            qty = sold_qty[lot]
            avg = sold_value[lot] / qty if qty else 0.0
            bought = lot.supermarket_purchase_date
            until = fields.Datetime.context_timestamp(self, last_sale[lot]).date() if lot in last_sale else today
            on_hand = sum(Quant.search([('lot_id', '=', lot.id), ('location_id.usage', '=', 'internal')]).mapped('quantity'))
            current = lot.product_id.lst_price
            rows.append({
                'lot_id': lot.id, 'product_id': lot.product_id.id,
                'purchase_date': bought, 'purchase_rate': cost,
                'received_qty': received[lot], 'sold_qty': qty, 'sales_value': sold_value[lot],
                'avg_selling_rate': avg,
                'margin_per_unit': avg - cost if qty else 0.0,
                'margin': sold_value[lot] - qty * cost,
                'days_held': (until - bought).days if bought else 0,
                'on_hand_qty': on_hand,
                'current_rate': current,
                'current_margin_per_unit': current - cost,
            })
        return rows

    def action_view(self):
        self.ensure_one()
        self.line_ids.unlink()
        self.env['supermarket.batch.margin.line'].create([dict(row, report_id=self.id) for row in self._rows()])
        return {
            'type': 'ir.actions.act_window',
            'name': _('Batch Margin as on %s', fields.Date.to_string(self.date)),
            'res_model': 'supermarket.batch.margin.line',
            'view_mode': 'list,pivot',
            'domain': [('report_id', '=', self.id)],
            'views': [(self.env.ref('santhigiri_supermarket.view_supermarket_batch_margin_line_list').id, 'list'),
                      (False, 'pivot')],
            'context': {'search_default_weighed': 1},
            'help': _('<p class="o_view_nocontent_smiling_face">No batches yet</p>'),
        }

    @api.model
    def action_open_report(self, locations=None):
        return self.create({'location_ids': [(6, 0, locations.ids)] if locations else []}).action_view()


class SupermarketBatchMarginLine(models.TransientModel):
    _name = 'supermarket.batch.margin.line'
    _description = 'Batch Margin Line'
    _order = 'purchase_date desc, product_id'

    report_id = fields.Many2one('supermarket.batch.margin', required=True, ondelete='cascade')
    lot_id = fields.Many2one('stock.lot', string='Batch', readonly=True)
    product_id = fields.Many2one('product.product', string='Item', readonly=True)
    is_weighed = fields.Boolean(compute='_compute_is_weighed', store=True)
    uom_id = fields.Many2one(related='product_id.uom_id', string='Per')
    company_id = fields.Many2one(related='report_id.company_id')
    currency_id = fields.Many2one(related='company_id.currency_id')
    purchase_date = fields.Date(string='Purchased On', readonly=True)
    purchase_rate = fields.Float(string='Purchase Rate', digits='Product Price', readonly=True)
    received_qty = fields.Float(string='Received', digits='Product Unit', readonly=True)
    sold_qty = fields.Float(string='Sold', digits='Product Unit', readonly=True)
    sales_value = fields.Monetary(string='Sales', readonly=True)
    avg_selling_rate = fields.Float(string='Avg Selling Rate', digits='Product Price', readonly=True)
    margin_per_unit = fields.Float(string='Margin / Unit', digits='Product Price', readonly=True,
                                   help='Average selling rate - purchase rate (per kg for weighed items).')
    margin = fields.Monetary(string='Margin', readonly=True)
    days_held = fields.Integer(string='Days Held', readonly=True, aggregator='max',
                               help='From purchase to the last sale (or today while unsold).')
    on_hand_qty = fields.Float(string='On Hand', digits='Product Unit', readonly=True)
    current_rate = fields.Float(string='Current Rate', digits='Product Price', readonly=True)
    current_margin_per_unit = fields.Float(string='Margin / Unit at Current Rate', digits='Product Price', readonly=True)

    @api.depends('product_id')
    def _compute_is_weighed(self):
        for line in self:
            line.is_weighed = bool(line.product_id.supermarket_plu)
