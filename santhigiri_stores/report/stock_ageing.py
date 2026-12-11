# -*- coding: utf-8 -*-
"""Stock Ageing: how long the stock on hand has been sitting in each location.

The on-hand quantity comes from ``stock.quant``, so it always matches the
Inventory app. Its age is worked out FIFO: stock is assumed to be consumed
oldest first, so what is left on hand belongs to the most recent receipts.
The on-hand quantity is matched against the completed movements *into* the
location, newest first, and each matched part is aged from that movement's
date. A department's stock is therefore aged from when it was issued to the
department, the Main Store's from when it was received.

Quants are not used for the age itself: when stock without a lot is merged
into one quant, the quant keeps the oldest date, which would make the whole
quantity look as old as its first unit.
"""
from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import UserError

#: (field suffix, label, highest age in days of the bucket - None for open).
AGEING_BUCKETS = [
    ('0_30', '0-30 Days', 30),
    ('31_60', '31-60 Days', 60),
    ('61_90', '61-90 Days', 90),
    ('91_180', '91-180 Days', 180),
    ('180_plus', 'Above 180 Days', None),
]


def _bucket_key(age):
    for key, _label, limit in AGEING_BUCKETS:
        if limit is None or age <= limit:
            return key


class StoresStockAgeing(models.TransientModel):
    _name = 'stores.stock.ageing'
    _description = 'Stock Ageing'

    location_ids = fields.Many2many(
        comodel_name='stock.location', string='Departments',
        domain="[('is_stores_location', '=', True)]",
        help='Leave empty to report on every Stores location you can see.',
    )
    categ_ids = fields.Many2many(
        comodel_name='product.category', string='Categories',
        help='Leave empty to report on every category.',
    )
    product_ids = fields.Many2many(
        comodel_name='product.product', string='Items',
        domain="[('is_storable', '=', True)]",
        help='Leave empty to report on every item.',
    )
    company_id = fields.Many2one(
        comodel_name='res.company', string='Company', required=True,
        default=lambda self: self.env.company,
    )
    date = fields.Date(
        string='As On', readonly=True, default=fields.Date.context_today,
    )
    line_ids = fields.One2many(
        comodel_name='stores.stock.ageing.line', inverse_name='ageing_id',
        string='Lines',
    )

    def _get_locations(self):
        """Selected locations, never wider than what the user may see."""
        self.ensure_one()
        allowed = self.env['stores.item.ledger']._stores_locations().filtered(
            lambda location: location.company_id in (self.company_id, self.env['res.company'])
        )
        return (self.location_ids & allowed) if self.location_ids else allowed

    def _product_domain(self):
        domain = [('product_id.is_storable', '=', True)]
        if self.product_ids:
            domain.append(('product_id', 'in', self.product_ids.ids))
        if self.categ_ids:
            domain.append(('product_id.categ_id', 'child_of', self.categ_ids.ids))
        return domain

    def _compute_ageing(self):
        """One dict per (location, item) with stock on hand."""
        self.ensure_one()
        locations = self._get_locations()
        if not locations:
            raise UserError(_(
                'No Stores locations found. Mark your Main Store and '
                'departments as Stores locations first.'
            ))
        today = fields.Date.context_today(self)
        quant_model = self.env['stock.quant'].sudo()
        move_line_model = self.env['stock.move.line'].sudo()
        product_domain = self._product_domain()

        rows = []
        for location in locations.sorted('complete_name'):
            on_hand = quant_model._read_group(
                [('location_id', 'child_of', location.id),
                 ('company_id', '=', self.company_id.id)] + product_domain,
                ['product_id'], ['quantity:sum', 'in_date:min'],
            )
            on_hand = {
                product: (qty, in_date) for product, qty, in_date in on_hand
                if product.uom_id.compare(qty, 0.0) > 0
            }
            if not on_hand:
                continue

            receipts = defaultdict(list)
            for move_line in move_line_model.search([
                ('state', '=', 'done'),
                ('company_id', '=', self.company_id.id),
                ('product_id', 'in', [product.id for product in on_hand]),
                ('location_dest_id', 'child_of', location.id),
                '!', ('location_id', 'child_of', location.id),
            ], order='date desc, id desc'):
                receipts[move_line.product_id].append(move_line)

            for product, (qty, quant_in_date) in on_hand.items():
                row = {
                    'location': location,
                    'product': product,
                    'quantity': qty,
                    'unit_cost': product.with_company(self.company_id).standard_price,
                    'oldest_date': False,
                }
                row.update({f'qty_{key}': 0.0 for key, _label, _limit in AGEING_BUCKETS})

                def _allocate(take, on_date):
                    age = max((today - on_date).days, 0)
                    row[f'qty_{_bucket_key(age)}'] += take
                    row['oldest_date'] = on_date

                remaining = qty
                for move_line in receipts[product]:
                    if product.uom_id.compare(remaining, 0.0) <= 0:
                        break
                    take = min(remaining, move_line.quantity_product_uom)
                    _allocate(take, fields.Datetime.context_timestamp(self, move_line.date).date())
                    remaining -= take
                # Stock with no receipt behind it (opening stock loaded
                # straight into quants, for one) is aged from the quant.
                if product.uom_id.compare(remaining, 0.0) > 0:
                    fallback = quant_in_date or fields.Datetime.now()
                    _allocate(remaining, fields.Datetime.context_timestamp(self, fallback).date())

                row['value'] = qty * row['unit_cost']
                row['oldest_age'] = (today - row['oldest_date']).days if row['oldest_date'] else 0
                rows.append(row)
        return rows

    def _create_lines(self):
        self.ensure_one()
        self.line_ids.unlink()
        rows = self._compute_ageing()
        self.env['stores.stock.ageing.line'].create([{
            'ageing_id': self.id,
            'location_id': row['location'].id,
            'product_id': row['product'].id,
            **{key: value for key, value in row.items() if key not in ('location', 'product')},
        } for row in rows])

    def action_view(self):
        self.ensure_one()
        self._create_lines()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Stock Ageing as on %s', fields.Date.to_string(self.date)),
            'res_model': 'stores.stock.ageing.line',
            'view_mode': 'list,pivot',
            'domain': [('ageing_id', '=', self.id)],
            'views': [
                (self.env.ref('santhigiri_stores.view_stores_stock_ageing_line_list').id, 'list'),
                (False, 'pivot'),
            ],
            'context': {'search_default_group_location': len(self.line_ids.location_id) > 1},
            'help': _(
                '<p class="o_view_nocontent_smiling_face">No stock on hand</p>'
                '<p>Stock on hand is split by age once items are received.</p>'
            ),
        }

    @api.model
    def action_open_ageing(self):
        """Menu entry: ageing of every item across the user's locations."""
        return self.create({}).action_view()

class StoresStockAgeingLine(models.TransientModel):
    _name = 'stores.stock.ageing.line'
    _description = 'Stock Ageing Line'
    _order = 'location_id, categ_id, product_id'

    ageing_id = fields.Many2one(
        comodel_name='stores.stock.ageing', required=True, ondelete='cascade',
    )
    location_id = fields.Many2one(
        comodel_name='stock.location', string='Department', readonly=True,
    )
    product_id = fields.Many2one(
        comodel_name='product.product', string='Item', readonly=True,
    )
    categ_id = fields.Many2one(
        related='product_id.categ_id', string='Category', store=True,
    )
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    company_id = fields.Many2one(related='ageing_id.company_id')
    currency_id = fields.Many2one(related='company_id.currency_id')
    quantity = fields.Float(string='On Hand', digits='Product Unit', readonly=True)
    qty_0_30 = fields.Float(string='0-30 Days', digits='Product Unit', readonly=True)
    qty_31_60 = fields.Float(string='31-60 Days', digits='Product Unit', readonly=True)
    qty_61_90 = fields.Float(string='61-90 Days', digits='Product Unit', readonly=True)
    qty_91_180 = fields.Float(string='91-180 Days', digits='Product Unit', readonly=True)
    qty_180_plus = fields.Float(string='Above 180 Days', digits='Product Unit', readonly=True)
    unit_cost = fields.Float(string='Unit Cost', digits='Product Price', readonly=True)
    value = fields.Monetary(string='Value', readonly=True)
    oldest_date = fields.Date(
        string='Oldest Receipt', readonly=True,
        help='Date of the oldest receipt still on hand, taking stock as used first in, first out.',
    )
    oldest_age = fields.Integer(string='Oldest Age (Days)', readonly=True, aggregator='max')

