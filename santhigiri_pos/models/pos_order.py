# -*- coding: utf-8 -*-
import json

from odoo import _, api, fields, models
from odoo.tools.misc import formatLang

from odoo.addons.santhigiri_masters.models.res_partner import CREDIT_CUSTOMER_TYPES


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    control_reason_id = fields.Many2one('pos.control.reason', string='Reason',
                                        help='Reason given for the discount, complimentary item '
                                             'or changed price on this line.')
    control_note = fields.Char(string='Reason Note')
    control_original_price = fields.Float(
        string='Price Before Override', digits='Product Price',
        help='Unit price before the cashier changed it.')

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + [
            'control_reason_id', 'control_note', 'control_original_price']

    def _control_full_price_incl(self, unit_price):
        self.ensure_one()
        order = self.order_id
        taxes = self.tax_ids.compute_all(unit_price, order.currency_id, self.qty,
                                         product=self.product_id, partner=order.partner_id)
        return taxes['total_included']

    def _control_log_vals(self):
        """Log entries for this line's discount / complimentary / override."""
        self.ensure_one()
        if not self.control_reason_id or self.order_id.is_refund:
            return []
        order = self.order_id
        base = {
            'company_id': order.company_id.id,
            'config_id': order.config_id.id,
            'session_id': order.session_id.id,
            'order_id': order.id,
            'order_ref': order.pos_reference or order.name,
            'order_line_id': self.id,
            'employee_id': order.employee_id.id,
            'user_id': order.user_id.id,
            'product_id': self.product_id.id,
            'qty': self.qty,
            'final_price': self.price_unit,
            'discount': self.discount,
            'reason_id': self.control_reason_id.id,
            'note': self.control_note,
        }
        currency = order.currency_id
        vals = []
        original = self.control_original_price
        if original and currency.compare_amounts(original, self.price_unit) != 0:
            given = self._control_full_price_incl(original) - self._control_full_price_incl(self.price_unit)
            vals.append(dict(base, control_type='price', original_price=original,
                             amount=currency.round(given)))
        if self.discount:
            full = self._control_full_price_incl(self.price_unit)
            given = full - self._control_full_price_incl(self.price_unit * (1 - self.discount / 100.0))
            vals.append(dict(base, control_type='complimentary' if self.discount >= 100 else 'discount',
                             original_price=self.price_unit, amount=currency.round(given)))
        return vals


class PosOrder(models.Model):
    _inherit = 'pos.order'

    control_refund_reason_id = fields.Many2one('pos.control.reason', string='Refund Reason')
    control_refund_note = fields.Char(string='Refund Note')
    control_log_ids = fields.One2many('pos.control.log', 'order_id', string='Control Log')
    # Advance orders: what the counter asked for (JSON), and the advance order
    # it led to, set here when the order is paid.
    advance_data = fields.Text(copy=False)
    advance_order_id = fields.Many2one('pos.advance.order', string='Advance Order', readonly=True,
                                       copy=False, index='btree_not_null')
    # Printed on the advance receipt / delivery bill (ADV/2026/0001).
    advance_ref = fields.Char(related='advance_order_id.name', string='Advance Order No.')
    # Delivery bill: items at full price, then -advance. Odoo's total is the
    # balance taken at delivery; show the full amount next to it.
    advance_deducted = fields.Monetary(string='Less: Advance Paid', compute='_compute_advance_amounts',
                                       store=True, currency_field='currency_id')
    amount_full = fields.Monetary(string='Order Total', compute='_compute_advance_amounts', store=True,
                                  currency_field='currency_id',
                                  help="Full amount of the items, before the advance paid earlier is taken off.")
    advance_balance = fields.Monetary(related='amount_total', string='Balance')

    @api.depends('lines.price_subtotal_incl', 'lines.product_id', 'amount_total')
    def _compute_advance_amounts(self):
        product = self.env['pos.config']._advance_product()
        for order in self:
            advance_lines = order.lines.filtered(lambda line: product and line.product_id == product)
            deducted = 0.0
            # Only a delivery bill: it holds other items and a minus advance line.
            if advance_lines and order.lines - advance_lines:
                deducted = -sum(line.price_subtotal_incl for line in advance_lines
                                if line.price_subtotal_incl < 0)
            order.advance_deducted = deducted
            order.amount_full = order.amount_total + deducted

    @api.model
    def _process_order(self, order, existing_order):
        # Set by the server only.
        order.pop('advance_order_id', None)
        order.pop('advance_ref', None)
        order.pop('advance_deducted', None)
        order.pop('amount_full', None)
        order.pop('advance_balance', None)
        return super()._process_order(order, existing_order)

    def validate_coupon_programs(self, point_changes, new_codes):
        """Points used from a card whose program asks for an OTP: refused
        unless the customer's code was verified for that card."""
        result = super().validate_coupon_programs(point_changes, new_codes)
        if not result.get('successful'):
            return result
        Otp = self.env['santhigiri.loyalty.otp']
        for card_id, change in point_changes.items():
            if change >= 0:
                continue
            card = self.env['loyalty.card'].sudo().browse(int(card_id)).exists()
            if card and card.program_id._santhigiri_needs_otp() and not Otp._verified_for(card):
                return {
                    'successful': False,
                    'payload': {'message': _('OTP verification is needed to redeem the points of %s.',
                                             card.partner_id.name or card.code)},
                }
        return result

    def add_loyalty_history_lines(self, coupon_data, coupon_updates):
        """Points used on this bill: the verified OTP of the card is used up."""
        result = super().add_loyalty_history_lines(coupon_data, coupon_updates)
        id_mapping = {item['old_id']: int(item['id']) for item in coupon_updates}
        Otp = self.env['santhigiri.loyalty.otp']
        for coupon in coupon_data:
            if not coupon.get('spent'):
                continue
            card_id = id_mapping.get(int(coupon['card_id'])) or int(coupon['card_id'])
            card = self.env['loyalty.card'].sudo().browse(card_id).exists()
            if card:
                Otp._verified_for(card).state = 'used'
        return result

    def action_pos_order_paid(self):
        result = super().action_pos_order_paid()
        self._control_create_logs()
        self._advance_process()
        return result

    def _advance_lines(self):
        product = self.env['pos.config']._advance_product()
        return self.lines.filtered(lambda line: product and line.product_id == product)

    def _advance_lines_amount(self):
        return sum(self._advance_lines().mapped('price_subtotal_incl'))

    def _advance_process(self):
        Advance = self.env['pos.advance.order']
        for order in self:
            if order.advance_order_id or not order.advance_data:
                continue
            try:
                data = json.loads(order.advance_data)
            except ValueError:
                continue
            action = data.get('action')
            amount = order.currency_id.round(order._advance_lines_amount())
            # The bill must still carry its advance line: +advance when booking,
            # -advance when delivering or refunding.
            if (action == 'book' and amount <= 0) or (action in ('settle', 'cancel') and amount >= 0):
                continue
            if action == 'book':
                order.advance_order_id = Advance._book_from_pos(order, data)
                continue
            advance = Advance.browse(data.get('id')).exists()
            if not advance:
                continue
            order.advance_order_id = advance
            if action == 'settle':
                advance._settle_from_pos(order)
            elif action == 'cancel':
                advance._cancel_from_pos(order, data.get('reason_id'), data.get('note'))

    def _control_create_logs(self):
        Log = self.env['pos.control.log'].sudo()
        for order in self:
            if Log.search_count([('order_id', '=', order.id), ('control_type', '!=', 'void')], limit=1):
                continue
            vals_list = []
            for line in order.lines:
                vals_list += line._control_log_vals()
            if order.is_refund and order.control_refund_reason_id:
                for line in order.lines:
                    vals_list.append({
                        'control_type': 'refund',
                        'company_id': order.company_id.id,
                        'config_id': order.config_id.id,
                        'session_id': order.session_id.id,
                        'order_id': order.id,
                        'order_ref': order.pos_reference or order.name,
                        'order_line_id': line.id,
                        'refunded_order_id': line.refunded_orderline_id.order_id.id,
                        'employee_id': order.employee_id.id,
                        'user_id': order.user_id.id,
                        'product_id': line.product_id.id,
                        'qty': line.qty,
                        'final_price': line.price_unit,
                        'discount': line.discount,
                        'amount': abs(line.price_subtotal_incl),
                        'reason_id': order.control_refund_reason_id.id,
                        'note': order.control_refund_note,
                    })
            if vals_list:
                Log.create(vals_list)

    @api.model
    def control_check_credit(self, config_id, partner_id, amount, order_uuid=False):
        """Customer Account (credit) at the counter. Returns '' when the sale may
        go on credit, else the message to show the cashier."""
        config = self.env['pos.config'].browse(config_id)
        company = config.company_id
        partner = self.env['res.partner'].browse(partner_id).with_company(company).commercial_partner_id
        if not partner:
            return _('Select the customer before taking the payment on Customer Account.')
        if partner.customer_type in CREDIT_CUSTOMER_TYPES and partner.customer_approval != 'approved':
            return _('%s is not approved for credit yet. A Sales Manager approves the customer first.',
                     partner.display_name)
        if not company.account_use_credit_limit or not partner.credit_limit:
            return ''
        # Credit sales in sessions not closed yet are not in the books yet.
        domain = [
            ('pos_order_id.partner_id', 'child_of', partner.id),
            ('session_id.state', '!=', 'closed'),
            ('company_id', '=', company.id),
        ]
        if order_uuid:
            domain.append(('pos_order_id.uuid', '!=', order_uuid))
        payments = self.env['pos.payment'].sudo().search(domain).filtered(
            lambda p: p.payment_method_id.type == 'pay_later')
        open_credit = sum(payments.mapped('amount'))
        total = partner.credit + partner.credit_to_invoice + open_credit + amount
        currency = company.currency_id
        if currency.compare_amounts(total, partner.credit_limit) <= 0:
            return ''
        return _('%(customer)s would reach %(total)s on credit; the credit limit is %(limit)s. '
                 'Take another payment method, or ask a Sales Manager to raise the limit.',
                 customer=partner.display_name,
                 total=formatLang(self.env, total, currency_obj=currency),
                 limit=formatLang(self.env, partner.credit_limit, currency_obj=currency))
