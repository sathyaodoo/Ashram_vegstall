# -*- coding: utf-8 -*-
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


@tagged('post_install', '-at_install')
class TestStoresBillMatch(TransactionCase):
    """BRS P-07: the vendor bill is checked against the PO rate and what was
    received; exceptions beyond the tolerance need approval to post."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        if not cls.env['account.journal'].search([('type', '=', 'purchase'), ('company_id', '=', cls.env.company.id)]):
            cls.skipTest(cls, 'No purchase journal: chart of accounts not installed')
        cls.vendor = cls.env['res.partner'].create({'name': 'Rice Mills', 'supplier_rank': 1})
        cls.rice = cls.env['product.product'].create({
            'name': 'Rice', 'is_storable': True, 'purchase_ok': True, 'purchase_method': 'receive',
            'supplier_taxes_id': [(5, 0, 0)],
        })
        cls.manager = new_test_user(cls.env, login='bill_mgr', groups='purchase.group_purchase_manager')
        cls.clerk = new_test_user(cls.env, login='bill_clerk', groups='account.group_account_invoice')
        cls.env['ir.config_parameter'].sudo().set_param('santhigiri_stores.bill_price_tolerance_pct', 2.0)
        cls.env['ir.config_parameter'].sudo().set_param('santhigiri_stores.bill_qty_tolerance_pct', 0.0)

    def _bill(self, ordered=10, received=8, price=50.0):
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [fields.Command.create({'product_id': self.rice.id, 'product_qty': ordered,
                                                  'price_unit': price, 'tax_ids': [(5, 0, 0)]})],
        })
        order.button_confirm()
        receipt = order._stores_create_grn()
        receipt.move_ids.quantity = received
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        bill = self.env['account.move'].browse(order.action_create_invoice()['res_id'])
        bill.invoice_date = fields.Date.today()
        return bill

    def test_bill_matching_the_receipt_posts(self):
        bill = self._bill()
        self.assertEqual(bill.invoice_line_ids.quantity, 8)            # Odoo bills what was received
        bill.invoice_line_ids.price_unit = 51                           # +2 %: within tolerance
        self.assertFalse(bill.stores_match_exceptions)
        bill.action_post()
        self.assertEqual(bill.state, 'posted')

    def test_exceptions_need_approval(self):
        bill = self._bill()
        bill.invoice_line_ids.write({'quantity': 10, 'price_unit': 55})
        self.assertIn('billed 10.0 Units, received 8.0', bill.stores_match_exceptions)
        self.assertIn('billed at 55.0, ordered at 50.0 (+10.0%)', bill.stores_match_exceptions)
        with self.assertRaisesRegex(UserError, 'does not match its Purchase Order'):
            bill.action_post()
        with self.assertRaisesRegex(UserError, 'Only a Purchase or Accounting Manager'):
            bill.with_user(self.clerk).action_open_match_approval()
        bill.with_user(self.manager).action_approve_match_exceptions('Vendor sent 2 bags extra; price agreed by phone')
        self.assertEqual(bill.stores_match_approved_by_id, self.manager)
        # Changing the bill after approval asks again.
        bill.invoice_line_ids.price_unit = 60
        with self.assertRaisesRegex(UserError, 'does not match'):
            bill.action_post()
        bill.with_user(self.manager).action_approve_match_exceptions('Final price')
        bill.action_post()
        self.assertEqual(bill.state, 'posted')

    def test_second_bill_counts_what_was_billed_before(self):
        first = self._bill(ordered=10, received=10)
        first.invoice_line_ids.quantity = 6
        first.action_post()
        order = first.invoice_line_ids.purchase_line_id.order_id
        second = self.env['account.move'].browse(order.action_create_invoice()['res_id'])
        second.invoice_date = fields.Date.today()
        self.assertEqual(second.invoice_line_ids.quantity, 4)
        self.assertFalse(second.stores_match_exceptions)
        second.invoice_line_ids.quantity = 5
        self.assertIn('billed 11.0 Units, received 10.0', second.stores_match_exceptions)
