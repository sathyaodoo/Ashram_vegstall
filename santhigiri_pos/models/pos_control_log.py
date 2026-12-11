# -*- coding: utf-8 -*-
from odoo import api, fields, models

from .pos_control_reason import CONTROL_TYPES


class PosControlLog(models.Model):
    """One discount, complimentary item, price override, refund or void at a
    counter, with the reason the cashier gave (BRS 7.4)."""
    _name = 'pos.control.log'
    _description = 'POS Control Log'
    _order = 'date desc, id desc'
    _rec_name = 'control_type'

    date = fields.Datetime(required=True, default=fields.Datetime.now, readonly=True)
    control_type = fields.Selection(CONTROL_TYPES, string='Type', required=True, readonly=True)
    company_id = fields.Many2one('res.company', required=True, readonly=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    config_id = fields.Many2one('pos.config', string='Counter', readonly=True, index=True)
    session_id = fields.Many2one('pos.session', string='Session', readonly=True)
    order_id = fields.Many2one('pos.order', string='Order', readonly=True, index='btree_not_null',
                               ondelete='set null')
    order_ref = fields.Char(string='Order Ref.', readonly=True,
                            help='Kept when the order itself was deleted.')
    order_line_id = fields.Many2one('pos.order.line', readonly=True, ondelete='set null')
    refunded_order_id = fields.Many2one('pos.order', string='Refund Of', readonly=True)
    employee_id = fields.Many2one('hr.employee', string='Cashier', readonly=True)
    user_id = fields.Many2one('res.users', string='User', readonly=True,
                              default=lambda self: self.env.user)
    product_id = fields.Many2one('product.product', string='Item', readonly=True)
    qty = fields.Float(string='Quantity', digits='Product Unit', readonly=True)
    original_price = fields.Monetary(string='Original Price', readonly=True,
                                     help='Unit price before the change (price overrides).')
    final_price = fields.Monetary(string='Charged Price', readonly=True)
    discount = fields.Float(string='Discount %', readonly=True)
    amount = fields.Monetary(string='Value', readonly=True,
                             help='Discounts / complimentary / overrides: amount given away (with tax). '
                                  'Refunds: amount refunded. Voids: quantity at the sales price.')
    reason_id = fields.Many2one('pos.control.reason', string='Reason', readonly=True, index=True)
    note = fields.Char(readonly=True)

    @api.model
    def log_voids(self, config_id, entries):
        """Called by the counter when items already sent to the kitchen are
        cancelled, or an order holding them is deleted."""
        config = self.env['pos.config'].browse(config_id)
        session = config.current_session_id
        products = self.env['product.product'].browse([e['product_id'] for e in entries]).exists()
        vals_list = []
        for entry in entries:
            product = products.filtered(lambda p: p.id == entry['product_id'])
            if not product:
                continue
            order = self.env['pos.order']
            if entry.get('order_uuid'):
                order = order.search([('uuid', '=', entry['order_uuid'])], limit=1)
            qty = abs(entry.get('qty') or 0.0)
            vals_list.append({
                'control_type': 'void',
                'company_id': config.company_id.id,
                'config_id': config.id,
                'session_id': session.id,
                'order_id': order.id,
                'order_ref': entry.get('order_ref') or order.pos_reference,
                'employee_id': entry.get('employee_id'),
                'product_id': product.id,
                'qty': qty,
                'final_price': product.lst_price,
                'amount': qty * product.lst_price,
                'reason_id': entry.get('reason_id'),
                'note': entry.get('note') or False,
            })
        self.sudo().create(vals_list)
        return True
