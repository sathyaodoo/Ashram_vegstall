# -*- coding: utf-8 -*-
"""Slow / Non-Moving Stock and Batch Audit.

Both are worked out fresh each time they are opened, like Stock Ageing,
from the completed stock movements and what is on hand now:

* Slow / Non-Moving Stock: per location and item on hand, the last time it
  was sold (to a customer: POS or delivery), how many days ago, and the
  value sitting on the shelf.
* Batch Audit: per batch (lot), what came in, what went out and how
  (sold, used in production, written off, back to the vendor), what is on
  hand, and any difference between the three.
"""
from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import UserError

#: Days without a sale from which an item counts as slow / non-moving.
SLOW_DAYS = 30
NON_MOVING_DAYS = 90

MOVEMENT_STATUS = [
    ('moving', 'Moving'),
    ('slow', 'Slow (30+ days)'),
    ('non_moving', 'Non-Moving (90+ days)'),
    ('never', 'Never Sold'),
]


def _local_date(record, value):
    return fields.Datetime.context_timestamp(record, value).date() if value else False


class StoresStockMovement(models.TransientModel):
    _name = 'stores.stock.movement'
    _description = 'Slow / Non-Moving Stock'

    company_id = fields.Many2one(
        comodel_name='res.company', required=True, default=lambda self: self.env.company,
    )
    location_ids = fields.Many2many(
        comodel_name='stock.location', string='Locations',
        help='Leave empty for every Stores location you can see.',
    )
    date = fields.Date(string='As On', readonly=True, default=fields.Date.context_today)
    line_ids = fields.One2many('stores.stock.movement.line', 'report_id')

    def _locations(self):
        self.ensure_one()
        locations = self.env['stores.item.ledger']._stores_locations().filtered(
            lambda location: location.company_id in (self.company_id, self.env['res.company'])
        )
        if self.location_ids:
            locations &= self.location_ids
        if not locations:
            raise UserError(_(
                'No Stores locations found. Mark your Main Store and departments as Stores locations first.'
            ))
        return locations

    def _rows(self):
        self.ensure_one()
        today = fields.Date.context_today(self)
        Quant = self.env['stock.quant'].sudo()
        MoveLine = self.env['stock.move.line'].sudo()
        rows = []
        for location in self._locations().sorted('complete_name'):
            on_hand = {
                product: (qty, in_date)
                for product, qty, in_date in Quant._read_group(
                    [('location_id', 'child_of', location.id), ('company_id', '=', self.company_id.id),
                     ('product_id.is_storable', '=', True)],
                    ['product_id'], ['quantity:sum', 'in_date:min'])
                if product.uom_id.compare(qty, 0.0) > 0
            }
            if not on_hand:
                continue
            last_sold = dict(MoveLine._read_group([
                ('state', '=', 'done'), ('company_id', '=', self.company_id.id),
                ('product_id', 'in', [p.id for p in on_hand]),
                ('location_id', 'child_of', location.id),
                ('location_dest_id.usage', '=', 'customer'),
            ], ['product_id'], ['date:max']))
            for product, (qty, in_date) in on_hand.items():
                sold = _local_date(self, last_sold.get(product))
                since = sold or _local_date(self, in_date) or today
                days = (today - since).days
                if not sold:
                    status = 'never'
                elif days >= NON_MOVING_DAYS:
                    status = 'non_moving'
                elif days >= SLOW_DAYS:
                    status = 'slow'
                else:
                    status = 'moving'
                cost = product.with_company(self.company_id).standard_price
                rows.append({
                    'location_id': location.id, 'product_id': product.id, 'quantity': qty,
                    'last_sold_date': sold, 'in_stock_since': _local_date(self, in_date),
                    'days_since_sale': days, 'status': status,
                    'unit_cost': cost, 'value': qty * cost,
                })
        return rows

    def action_view(self):
        self.ensure_one()
        self.line_ids.unlink()
        self.env['stores.stock.movement.line'].create([dict(row, report_id=self.id) for row in self._rows()])
        return {
            'type': 'ir.actions.act_window',
            'name': _('Slow / Non-Moving Stock as on %s', fields.Date.to_string(self.date)),
            'res_model': 'stores.stock.movement.line',
            'view_mode': 'list,pivot',
            'domain': [('report_id', '=', self.id)],
            'views': [(self.env.ref('santhigiri_stores.view_stores_stock_movement_line_list').id, 'list'),
                      (False, 'pivot')],
            'context': {'search_default_not_moving': 1},
            'help': _('<p class="o_view_nocontent_smiling_face">Everything on hand has sold in the last %s days</p>',
                      SLOW_DAYS),
        }

    @api.model
    def action_open_report(self, locations=None):
        return self.create({'location_ids': [(6, 0, locations.ids)] if locations else []}).action_view()


class StoresStockMovementLine(models.TransientModel):
    _name = 'stores.stock.movement.line'
    _description = 'Slow / Non-Moving Stock Line'
    _order = 'days_since_sale desc, location_id, product_id'

    report_id = fields.Many2one('stores.stock.movement', required=True, ondelete='cascade')
    location_id = fields.Many2one('stock.location', string='Location', readonly=True)
    product_id = fields.Many2one('product.product', string='Item', readonly=True)
    categ_id = fields.Many2one(related='product_id.categ_id', string='Category', store=True)
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    company_id = fields.Many2one(related='report_id.company_id')
    currency_id = fields.Many2one(related='company_id.currency_id')
    quantity = fields.Float(string='On Hand', digits='Product Unit', readonly=True)
    last_sold_date = fields.Date(string='Last Sold', readonly=True)
    in_stock_since = fields.Date(string='In Stock Since', readonly=True)
    days_since_sale = fields.Integer(
        string='Days Since Last Sale', readonly=True, aggregator='max',
        help='Days since it was last sold here; never sold: days since it came in.',
    )
    status = fields.Selection(MOVEMENT_STATUS, readonly=True)
    unit_cost = fields.Float(string='Unit Cost', digits='Product Price', readonly=True)
    value = fields.Monetary(string='Value Locked', readonly=True)


class StoresBatchAudit(models.TransientModel):
    _name = 'stores.batch.audit'
    _description = 'Batch Audit'

    company_id = fields.Many2one(
        comodel_name='res.company', required=True, default=lambda self: self.env.company,
    )
    location_ids = fields.Many2many(
        comodel_name='stock.location', string='Locations',
        help='Only batches that have been in these locations. Empty: every batch.',
    )
    date = fields.Date(string='As On', readonly=True, default=fields.Date.context_today)
    line_ids = fields.One2many('stores.batch.audit.line', 'report_id')

    def _rows(self):
        """Per batch: in (received, adjusted in, customer returns), out by
        kind, on hand in the company's internal locations, difference."""
        self.ensure_one()
        MoveLine = self.env['stock.move.line'].sudo()
        Quant = self.env['stock.quant'].sudo()
        totals = defaultdict(lambda: defaultdict(float))
        first_in = {}
        for line in MoveLine.search([
            ('state', '=', 'done'), ('company_id', '=', self.company_id.id), ('lot_id', '!=', False),
        ], order='date, id'):
            src, dest = line.location_id.usage, line.location_dest_id.usage
            if src == 'internal' and dest == 'internal':
                continue
            qty, lot = line.quantity_product_uom, line.lot_id
            row = totals[lot]
            if dest == 'internal':
                if src == 'customer':
                    row['sold_qty'] -= qty
                else:
                    row['received_qty'] += qty
                    first_in.setdefault(lot, line.date)
            elif src == 'internal':
                kind = {'customer': 'sold_qty', 'production': 'used_qty', 'inventory': 'written_off_qty',
                        'supplier': 'vendor_return_qty'}.get(dest, 'written_off_qty')
                row[kind] += qty
        on_hand = defaultdict(float)
        places = defaultdict(set)
        for quant in Quant.search([
            ('company_id', '=', self.company_id.id), ('lot_id', 'in', [lot.id for lot in totals]),
            ('location_id.usage', '=', 'internal'), ('quantity', '!=', 0),
        ]):
            on_hand[quant.lot_id] += quant.quantity
            places[quant.lot_id].add(quant.location_id.display_name)
        if self.location_ids:
            been_there = MoveLine.search([
                ('state', '=', 'done'), ('lot_id', 'in', [lot.id for lot in totals]),
                '|', ('location_id', 'child_of', self.location_ids.ids),
                ('location_dest_id', 'child_of', self.location_ids.ids),
            ]).lot_id
            totals = {lot: row for lot, row in totals.items() if lot in been_there}
        rows = []
        for lot, row in totals.items():
            out = row['sold_qty'] + row['used_qty'] + row['written_off_qty'] + row['vendor_return_qty']
            rows.append({
                'lot_id': lot.id, 'product_id': lot.product_id.id,
                'received_date': _local_date(self, first_in.get(lot)),
                'received_qty': row['received_qty'], 'sold_qty': row['sold_qty'],
                'used_qty': row['used_qty'], 'written_off_qty': row['written_off_qty'],
                'vendor_return_qty': row['vendor_return_qty'],
                'on_hand_qty': on_hand[lot],
                'variance_qty': row['received_qty'] - out - on_hand[lot],
                'locations': ', '.join(sorted(places[lot])),
            })
        return rows

    def action_view(self):
        self.ensure_one()
        self.line_ids.unlink()
        self.env['stores.batch.audit.line'].create([dict(row, report_id=self.id) for row in self._rows()])
        return {
            'type': 'ir.actions.act_window',
            'name': _('Batch Audit as on %s', fields.Date.to_string(self.date)),
            'res_model': 'stores.batch.audit.line',
            'view_mode': 'list,pivot',
            'domain': [('report_id', '=', self.id)],
            'views': [(self.env.ref('santhigiri_stores.view_stores_batch_audit_line_list').id, 'list'),
                      (False, 'pivot')],
            'context': {'search_default_group_month': 1},
            'help': _('<p class="o_view_nocontent_smiling_face">No batches yet</p>'
                      '<p>Batches appear once batch-tracked items are received.</p>'),
        }

    @api.model
    def action_open_report(self, locations=None):
        return self.create({'location_ids': [(6, 0, locations.ids)] if locations else []}).action_view()


class StoresBatchAuditLine(models.TransientModel):
    _name = 'stores.batch.audit.line'
    _description = 'Batch Audit Line'
    _order = 'received_date desc, product_id, lot_id'

    report_id = fields.Many2one('stores.batch.audit', required=True, ondelete='cascade')
    lot_id = fields.Many2one('stock.lot', string='Batch', readonly=True)
    product_id = fields.Many2one('product.product', string='Item', readonly=True)
    categ_id = fields.Many2one(related='product_id.categ_id', string='Category', store=True)
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    expiration_date = fields.Datetime(related='lot_id.expiration_date', string='Expiry')
    received_date = fields.Date(string='Received', readonly=True)
    received_qty = fields.Float(string='Qty Received', digits='Product Unit', readonly=True)
    sold_qty = fields.Float(string='Sold', digits='Product Unit', readonly=True)
    used_qty = fields.Float(string='Used in Production', digits='Product Unit', readonly=True)
    written_off_qty = fields.Float(string='Written Off', digits='Product Unit', readonly=True,
                                   help='Wastage, scrap and stock count losses.')
    vendor_return_qty = fields.Float(string='Returned to Vendor', digits='Product Unit', readonly=True)
    on_hand_qty = fields.Float(string='On Hand', digits='Product Unit', readonly=True)
    variance_qty = fields.Float(
        string='Variance', digits='Product Unit', readonly=True,
        help='Received - sold - used - written off - returned - on hand. Not zero: '
             'stock went somewhere without a record.',
    )
    locations = fields.Char(string='Now In', readonly=True)
