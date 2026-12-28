# -*- coding: utf-8 -*-
from collections import defaultdict

from odoo import fields, http
from odoo.exceptions import MissingError
from odoo.http import request
from odoo.tools import consteq

from odoo.addons.pos_self_order.controllers.orders import PosSelfOrderController


class KitchenSelfOrderController(PosSelfOrderController):

    @http.route()
    def process_order(self, order, access_token, table_identifier, device_type):
        """QR orders skip the waiter's "Send": put them on the station
        displays here, once the customer's lines are saved."""
        qty_before = self._kitchen_qty_before(order)
        result = super().process_order(order, access_token, table_identifier, device_type)
        orders = request.env['pos.order'].sudo().browse([o['id'] for o in result['pos.order']])
        orders._kitchen_after_self_order(qty_before)
        # The order now records what was sent: hand that back to the phone.
        for values, record in zip(result['pos.order'], orders):
            values['last_order_preparation_change'] = record.last_order_preparation_change
            values['self_cancel_deadline'] = fields.Datetime.to_string(record.self_cancel_deadline) or False
        return result

    @http.route('/santhigiri_kitchen/self_order/cancel_last', auth='public', type='jsonrpc', website=True)
    def kitchen_self_order_cancel_last(self, access_token, order_id, order_access_token):
        """Cancel what the customer just ordered, within the cancel window."""
        pos_config = self._verify_pos_config(access_token)
        order = pos_config.env['pos.order'].sudo().browse(order_id)
        if not order.exists() or order.config_id != pos_config \
                or not consteq(order.access_token or '', order_access_token or ''):
            raise MissingError(request.env._('Your order does not exist or has been removed'))
        order._kitchen_cancel_last_self_order()
        return self._generate_return_values(order, pos_config)

    def _kitchen_qty_before(self, order):
        """Dish quantities on the order before this submission."""
        qty = defaultdict(float)
        if isinstance(order.get('id'), int):
            existing = request.env['pos.order'].sudo().browse(order['id']).exists()
            for line in existing.lines:
                qty[line.product_id.id] += line.qty
        return qty

    @http.route('/santhigiri_kitchen/self_order/availability', auth='public', type='jsonrpc', website=True)
    def kitchen_self_order_availability(self, access_token):
        """Dishes left, for the QR menu's "Sold out" badges."""
        pos_config = self._verify_pos_config(access_token, check_active_session=False)
        return pos_config.sudo().kitchen_pos_availability()
