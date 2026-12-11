# -*- coding: utf-8 -*-
"""Vendor Performance (BRS P-08): price, quality, rejection, delivery,
service and payment terms per vendor over a period."""
from collections import defaultdict
from datetime import timedelta

from odoo import _, api, fields, models

from .res_partner import DELIVERY_BANDS, QUALITY_BANDS, RATINGS, _rating


class MastersVendorPerformance(models.TransientModel):
    _name = 'masters.vendor.performance'
    _description = 'Vendor Performance'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    date_from = fields.Date(string='From', required=True,
                            default=lambda self: fields.Date.context_today(self) - timedelta(days=365))
    date_to = fields.Date(string='To', required=True, default=fields.Date.context_today)
    line_ids = fields.One2many('masters.vendor.performance.line', 'report_id')

    def _rows(self):
        self.ensure_one()
        start = fields.Datetime.to_datetime(self.date_from)
        end = fields.Datetime.to_datetime(self.date_to) + timedelta(days=1)
        lines = self.env['purchase.order.line'].sudo().search([
            ('order_id.state', 'in', ('purchase', 'done')), ('company_id', '=', self.company_id.id),
            ('order_id.date_approve', '>=', start), ('order_id.date_approve', '<', end),
            ('display_type', '=', False), ('product_id', '!=', False),
        ])
        stats = defaultdict(lambda: defaultdict(float))
        orders = defaultdict(set)
        # Market rate per item: what all vendors charged in the period (per item unit).
        market_qty, market_value = defaultdict(float), defaultdict(float)
        for line in lines:
            qty = line.product_uom_id._compute_quantity(line.product_qty, line.product_id.uom_id)
            value = line.price_subtotal
            market_qty[line.product_id] += qty
            market_value[line.product_id] += value
        for line in lines:
            vendor = line.order_id.partner_id.commercial_partner_id
            orders[vendor].add(line.order_id.id)
            qty = line.product_uom_id._compute_quantity(line.product_qty, line.product_id.uom_id)
            stat = stats[vendor]
            stat['value'] += line.order_id.currency_id._convert(
                line.price_subtotal, self.company_id.currency_id, self.company_id, line.order_id.date_approve.date())
            if qty and market_qty[line.product_id]:
                market_rate = market_value[line.product_id] / market_qty[line.product_id]
                stat['at_market'] += qty * market_rate
                stat['at_vendor'] += line.price_subtotal
            for move in line.move_ids.filtered(lambda m: m.state == 'done' and m.picking_code == 'incoming'):
                stat['received'] += move.quantity
                stat['rejected'] += move.stores_rejected_qty
                stat['short'] += move.masters_short_qty
                stat['receipts'] += 1
                if move.date and line.date_planned and move.date.date() <= line.date_planned.date():
                    stat['on_time'] += 1
                if move.date and line.order_id.date_approve:
                    stat['lead_days'] += (move.date - line.order_id.date_approve).total_seconds() / 86400
        rows = []
        for vendor, stat in stats.items():
            received = stat['received'] + stat['rejected']
            quality = stat['received'] / received * 100 if received else -1
            on_time = stat['on_time'] / stat['receipts'] * 100 if stat['receipts'] else -1
            rows.append({
                'partner_id': vendor.id,
                'order_count': len(orders[vendor]),
                'order_value': stat['value'],
                'price_variance': (stat['at_vendor'] - stat['at_market']) / stat['at_market'] * 100
                if stat['at_market'] else 0.0,
                'received_qty': stat['received'], 'rejected_qty': stat['rejected'], 'short_qty': stat['short'],
                'quality_rate': max(quality, 0.0), 'quality_rating': _rating(quality, QUALITY_BANDS),
                'on_time_rate': max(on_time, 0.0), 'delivery_rating': _rating(on_time, DELIVERY_BANDS),
                'lead_days': stat['lead_days'] / stat['receipts'] if stat['receipts'] else 0.0,
                'payment_term_id': vendor.with_company(self.company_id).property_supplier_payment_term_id.id,
                'service_rating': vendor.vendor_service_rating,
                'vendor_status': vendor.vendor_status,
            })
        return rows

    def action_view(self):
        self.ensure_one()
        self.line_ids.unlink()
        self.env['masters.vendor.performance.line'].create([dict(row, report_id=self.id) for row in self._rows()])
        return {
            'type': 'ir.actions.act_window',
            'name': _('Vendor Performance %(start)s to %(end)s', start=self.date_from, end=self.date_to),
            'res_model': 'masters.vendor.performance.line',
            'view_mode': 'list,pivot',
            'domain': [('report_id', '=', self.id)],
            'context': {'create': False},
            'help': _('<p class="o_view_nocontent_smiling_face">No confirmed purchases in this period</p>'),
        }

    @api.model
    def action_open_report(self):
        return self.create({}).action_view()


class MastersVendorPerformanceLine(models.TransientModel):
    _name = 'masters.vendor.performance.line'
    _description = 'Vendor Performance Line'
    _order = 'order_value desc'

    report_id = fields.Many2one('masters.vendor.performance', required=True, ondelete='cascade')
    partner_id = fields.Many2one('res.partner', string='Vendor', readonly=True)
    vendor_category = fields.Selection(related='partner_id.vendor_category')
    company_id = fields.Many2one(related='report_id.company_id')
    currency_id = fields.Many2one(related='company_id.currency_id')
    order_count = fields.Integer(string='Orders', readonly=True)
    order_value = fields.Monetary(string='Purchased', readonly=True)
    price_variance = fields.Float(string='Price vs Market (%)', digits=(5, 1), readonly=True, aggregator='avg',
                                  help='How much more (+) or less (-) this vendor charged than the average '
                                       'all vendors charged for the same items in the period.')
    received_qty = fields.Float(string='Accepted Qty', readonly=True)
    rejected_qty = fields.Float(string='Rejected Qty', readonly=True)
    short_qty = fields.Float(string='Short Qty', readonly=True)
    quality_rate = fields.Float(string='Accepted (%)', digits=(5, 1), readonly=True, aggregator='avg')
    quality_rating = fields.Selection(RATINGS, readonly=True)
    on_time_rate = fields.Float(string='On Time (%)', digits=(5, 1), readonly=True, aggregator='avg')
    delivery_rating = fields.Selection(RATINGS, readonly=True)
    lead_days = fields.Float(string='Avg Lead Time (days)', digits=(5, 1), readonly=True, aggregator='avg')
    service_rating = fields.Selection(RATINGS, readonly=True)
    payment_term_id = fields.Many2one('account.payment.term', string='Payment Terms', readonly=True)
    vendor_status = fields.Selection([('approved', 'Approved'), ('blocked', 'Blocked')], readonly=True)
