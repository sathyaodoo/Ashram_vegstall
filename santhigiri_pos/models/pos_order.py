# -*- coding: utf-8 -*-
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

    def action_pos_order_paid(self):
        result = super().action_pos_order_paid()
        self._control_create_logs()
        return result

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
