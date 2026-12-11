# -*- coding: utf-8 -*-
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@tagged('post_install', '-at_install')
class TestPosControls(TestPoSCommon):
    """BRS 7.4: reasons, control log, credit at the counter."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.basic_config
        cls.item = cls.env['product.product'].create({
            'name': 'Masala Dosa', 'type': 'consu', 'available_in_pos': True,
            'list_price': 100.0, 'taxes_id': [(5, 0, 0)],
        })
        cls.reason = cls.env.ref('santhigiri_pos.reason_regular')
        cls.void_reason = cls.env.ref('santhigiri_pos.reason_customer_changed')

    def _log(self, order):
        return self.env['pos.control.log'].search([('order_id', '=', order.id)])

    def test_discount_complimentary_and_price_override_are_logged(self):
        self.open_new_session()
        orders = self._create_orders([{'pos_order_lines_ui_args': [
            {'product': self.item, 'quantity': 2, 'discount': 20,
             'control_reason_id': self.reason.id, 'control_note': 'bulk'},
            {'product': self.item, 'quantity': 1, 'discount': 100,
             'control_reason_id': self.env.ref('santhigiri_pos.reason_guest').id},
            {'product': self.item, 'quantity': 1, 'control_original_price': 120.0,
             'control_reason_id': self.env.ref('santhigiri_pos.reason_price_wrong').id},
            (self.item, 1),                         # no change, nothing logged
        ]}])
        order = next(iter(orders.values()))
        self.assertEqual(order.state, 'paid')
        logs = self._log(order)
        got = sorted((l.control_type, l.qty, l.amount, l.reason_id.name) for l in logs)
        self.assertEqual(got, [
            ('complimentary', 1.0, 100.0, 'Guest of the Ashram'),
            ('discount', 2.0, 40.0, 'Regular / bulk customer'),
            ('price', 1.0, 20.0, 'Shelf price differs from system'),
        ])
        self.assertEqual(logs.filtered(lambda l: l.control_type == 'discount').note, 'bulk')
        self.assertTrue(all(l.config_id == self.config and l.session_id == self.pos_session for l in logs))
        # Paying again (e.g. re-sync) does not log twice.
        order._control_create_logs()
        self.assertEqual(len(self._log(order)), 3)

    def test_refund_reason_is_logged(self):
        self.open_new_session()
        sale = next(iter(self._create_orders([{'pos_order_lines_ui_args': [(self.item, 2)]}]).values()))
        refund_reason = self.env.ref('santhigiri_pos.reason_quality')
        refund = self.env['pos.order'].browse([o.id for o in self._create_orders([{
            'pos_order_lines_ui_args': [{'product': self.item, 'quantity': -1,
                                         'refunded_orderline_id': sale.lines.id}],
            'pos_order_ui_args': {'is_refund': True, 'control_refund_reason_id': refund_reason.id,
                                  'control_refund_note': 'cold'},
        }]).values() if o != sale])
        self.assertEqual((refund.state, refund.is_refund, refund.control_refund_reason_id), ('paid', True, refund_reason))
        log = self._log(refund)
        self.assertEqual((log.control_type, log.qty, log.amount, log.reason_id, log.note, log.refunded_order_id),
                         ('refund', -1.0, 100.0, refund_reason, 'cold', sale))

    def test_voids_from_the_counter(self):
        self.open_new_session()
        self.env['pos.control.log'].log_voids(self.config.id, [{
            'product_id': self.item.id, 'qty': 2, 'order_uuid': 'not-synced-yet', 'order_ref': 'T5',
            'reason_id': self.void_reason.id, 'note': 'left',
        }])
        log = self.env['pos.control.log'].search([('control_type', '=', 'void')])
        self.assertEqual((log.qty, log.amount, log.order_ref, log.session_id, log.reason_id),
                         (2.0, 200.0, 'T5', self.pos_session, self.void_reason))

    def test_credit_at_the_counter(self):
        self.env.user.group_ids |= self.env.ref('sales_team.group_sale_manager')
        self.company.account_use_credit_limit = True
        Order = self.env['pos.order']
        customer = self.customer
        customer.write({'customer_type': 'institutional', 'customer_approval': 'to_approve'})
        self.open_new_session()
        self.assertIn('not approved', Order.control_check_credit(self.config.id, customer.id, 50.0))

        customer.write({'customer_approval': 'approved'})
        self.assertEqual(Order.control_check_credit(self.config.id, customer.id, 5000.0), '',
                         'no credit limit set: allowed')
        customer.credit_limit = 300.0
        # 200 already on credit in this open session (not posted yet).
        self._create_orders([{'pos_order_lines_ui_args': [(self.item, 2)], 'customer': customer,
                              'payments': [(self.pay_later_pm, 200.0)]}])
        self.assertEqual(Order.control_check_credit(self.config.id, customer.id, 100.0), '')
        self.assertIn('credit limit', Order.control_check_credit(self.config.id, customer.id, 150.0))
        self.assertIn('Select the customer', Order.control_check_credit(self.config.id, False, 10.0))

    def test_reasons_load_in_the_counter(self):
        self.open_new_session()
        data = self.pos_session.load_data(['pos.control.reason'])
        names = [r['name'] for r in data['pos.control.reason']]
        self.assertIn('Other', names)


@tagged('post_install', '-at_install')
class TestPosControlsTour(TestPointOfSaleHttpCommon):

    def test_discount_reason_and_payment_reference(self):
        self.main_pos_config.write({'manual_discount': True, 'control_discount_limit': 10.0})
        self.bank_payment_method.control_require_reference = True
        self.start_pos_tour('santhigiri_pos_controls', login='pos_admin')
        order = self.env['pos.order'].search([('config_id', '=', self.main_pos_config.id)], limit=1)
        self.assertEqual(order.state, 'paid')
        line = order.lines
        self.assertEqual((line.discount, line.control_reason_id.name), (20.0, 'Regular / bulk customer'))
        self.assertEqual(order.payment_ids.payment_ref_no, 'UPI-778899')
        log = self.env['pos.control.log'].search([('order_id', '=', order.id)])
        self.assertEqual(log.control_type, 'discount')
