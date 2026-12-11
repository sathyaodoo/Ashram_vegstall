# -*- coding: utf-8 -*-
import math
from urllib.parse import quote
from collections import defaultdict

from odoo import api, fields, models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    is_kitchen_pos = fields.Boolean(
        string='Restaurant Kitchen',
        help='Sell from the Kitchen app: batch dishes from Ready Food, Made '
             'to Order dishes from their station, with Sold out shown on the '
             'product.',
    )

    parcel_product_id = fields.Many2one(
        'product.product', string='Parcel Charges Item',
        help='The bill line that carries the parcel charges of a Takeaway '
             'order. Set by Set Up Order Types.',
    )

    def _get_special_products(self):
        # Loaded in the POS but kept off the product grid, like the tip.
        return super()._get_special_products() | self.env['pos.config'].sudo().search([]).parcel_product_id

    @api.model
    def _load_pos_self_data_fields(self, pos_config_id):
        # The QR menu shows Sold out for a kitchen POS.
        return super()._load_pos_self_data_fields(pos_config_id) + ['is_kitchen_pos']

    def _kitchen_table_qr_rows(self):
        """One QR code per table, for the Table QR Codes report."""
        self.ensure_one()
        if self.self_ordering_mode != 'mobile' or not self.module_pos_restaurant:
            return []
        rows = []
        for table in self.floor_ids.table_ids.sorted(lambda t: (t.floor_id.sequence, t.floor_id.id, t.table_number)):
            url = self._get_self_order_url(table.id)
            rows.append({
                'floor': table.floor_id.name,
                'table': table.table_number,
                'url': url,
                'qr_src': '/report/barcode/?barcode_type=QR&width=440&height=440&value=%s' % quote(url, safe=''),
            })
        return rows

    @api.model
    def _kitchen_table_qr_pairs(self, rows):
        """Two QR cards per printed row."""
        return [rows[i:i + 2] for i in range(0, len(rows), 2)]

    def kitchen_pos_availability(self, clamp=True):
        """How many of each dish this POS can still sell, by product template.

        Batch Cooked: Ready Food stock. Made to Order: whole portions the
        station's ingredients still make. Both net of dishes already on
        open table orders, which are only taken from stock at payment.
        ``clamp=False`` keeps negative figures: more ordered than there is.
        """
        self.ensure_one()
        if not self.is_kitchen_pos:
            return {}
        company = self.company_id
        Product = self.env['product.product'].sudo().with_company(company)
        dishes = Product.search([
            ('kitchen_item_type', '=', 'dish'),
            ('available_in_pos', '=', True),
            ('company_id', 'in', [company.id, False]),
        ])
        if not dishes:
            return {}
        pending = defaultdict(float)
        for line in self.env['pos.order.line'].sudo().search([
            ('order_id.state', '=', 'draft'),
            ('order_id.session_id.state', '=', 'opened'),
            ('order_id.company_id', '=', company.id),
            ('product_id', 'in', dishes.ids),
        ]):
            pending[line.product_id] += line.qty

        result = {}
        ready = company._kitchen_ready_location()
        batch = dishes.filtered(lambda d: d.dish_preparation == 'batch')
        if ready:
            for dish in batch.with_context(location=ready.id):
                left = dish.qty_available - pending[dish]
                result[dish.product_tmpl_id.id] = max(left, 0.0) if clamp else left

        # Ingredient needs of one portion, per station location.
        needs = {}
        for dish in dishes - batch:
            recipe = self.env['mrp.bom'].sudo()._bom_find(dish, company_id=company.id, bom_type='phantom')[dish]
            station = company._kitchen_department_for_station(dish.kitchen_station)
            if not recipe or not station:
                continue
            per_portion = defaultdict(float)
            _boms, lines = recipe.explode(dish, 1.0)
            for bom_line, data in lines:
                component = bom_line.product_id
                per_portion[component] += bom_line.product_uom_id._compute_quantity(data['qty'], component.uom_id)
            needs[dish] = (station, per_portion)

        stock = {}
        for station, per_portion in needs.values():
            for component in per_portion:
                key = (station, component)
                if key not in stock:
                    stock[key] = component._stores_usable_qty(station)
        for dish, (station, per_portion) in needs.items():
            for component, qty in per_portion.items():
                stock[station, component] -= qty * pending[dish]
        for dish, (station, per_portion) in needs.items():
            portions = min(
                (stock[station, component] / qty for component, qty in per_portion.items() if qty > 0),
                default=0.0,
            )
            portions = math.floor(portions + 1e-6)
            result[dish.product_tmpl_id.id] = max(portions, 0) if clamp else portions
        return result

    @api.model
    def _kitchen_notify_availability(self, companies):
        configs = self.sudo().search([
            ('is_kitchen_pos', '=', True),
            ('company_id', 'in', companies.ids),
            ('session_ids.state', 'in', ('opening_control', 'opened')),
        ])
        for config in configs:
            config._notify('KITCHEN_STOCK', config.kitchen_pos_availability())
