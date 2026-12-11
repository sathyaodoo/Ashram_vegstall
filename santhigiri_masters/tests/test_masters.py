# -*- coding: utf-8 -*-
from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


@tagged('post_install', '-at_install')
class TestMasters(TransactionCase):
    """BRS 4: vendor, customer and item masters."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Green Farms', 'is_company': True, 'supplier_rank': 1, 'vendor_category': 'vegetable',
        })
        cls.onion = cls.env['product.product'].create({
            'name': 'Onion', 'is_storable': True, 'purchase_ok': True, 'standard_price': 30,
        })
        cls.buyer = new_test_user(cls.env, login='mst_buyer', groups='purchase.group_purchase_user')
        cls.sales_manager = new_test_user(cls.env, login='mst_sales_mgr',
                                          groups='sales_team.group_sale_manager,base.group_partner_manager')
        cls.salesman = new_test_user(cls.env, login='mst_sales', groups='sales_team.group_sale_salesman,base.group_partner_manager')

    def _po(self, qty, price, partner=None):
        order = self.env['purchase.order'].create({
            'partner_id': (partner or self.vendor).id,
            'order_line': [fields.Command.create({'product_id': self.onion.id, 'product_qty': qty,
                                                  'price_unit': price})],
        })
        order.button_confirm()
        return order

    def _receive(self, order, accepted, rejected=0.0):
        receipt = order._stores_create_grn()
        receipt.move_ids.write({'quantity': accepted, 'stores_rejected_qty': rejected,
                                'stores_reject_reason': rejected and 'Rotten' or False})
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        return receipt

    # ------------------------------------------------------------------
    # Vendors
    # ------------------------------------------------------------------

    def test_blocked_vendor_cannot_get_an_order(self):
        with self.assertRaisesRegex(UserError, 'Only a Purchase Manager'):
            self.vendor.with_user(self.buyer).action_open_vendor_block()
        with self.assertRaisesRegex(UserError, 'reason'):
            self.vendor.action_vendor_block('  ')
        draft = self.env['purchase.order'].create({'partner_id': self.vendor.id})
        self.vendor.action_vendor_block('Rotten deliveries')
        self.assertEqual((self.vendor.vendor_status, self.vendor.vendor_blocked_by_id), ('blocked', self.env.user))
        with self.assertRaisesRegex(UserError, 'blocked: Rotten deliveries'):
            self.env['purchase.order'].create({'partner_id': self.vendor.id})
        with self.assertRaisesRegex(UserError, 'blocked'):
            draft.button_confirm()
        # A contact of the vendor is blocked with it.
        contact = self.env['res.partner'].create({'name': 'Ravi', 'parent_id': self.vendor.id})
        with self.assertRaisesRegex(UserError, 'blocked'):
            self.env['purchase.order'].create({'partner_id': contact.id})
        self.vendor.action_vendor_unblock()
        self.assertFalse(self.vendor.vendor_block_reason)
        draft.button_confirm()
        self.assertEqual(draft.state, 'purchase')

    def test_ratings_and_rejection_history(self):
        self.assertFalse(self.vendor.vendor_quality_rating)          # no receipts yet
        self._receive(self._po(10, 20), accepted=8, rejected=2)     # 80 % accepted
        short = self._receive(self._po(10, 20), accepted=7)          # 3 short
        self.vendor.invalidate_recordset()
        self.assertAlmostEqual(self.vendor.vendor_quality_rate, 15 / 17 * 100, places=1)
        self.assertEqual(self.vendor.vendor_quality_rating, 'poor')
        self.assertEqual(self.vendor.vendor_rejection_count, 2)
        self.assertEqual(short.move_ids.masters_short_qty, 3)
        action = self.vendor.action_view_vendor_rejections()
        self.assertEqual(len(self.env['stock.move'].search(action['domain'])), 2)

    def test_last_purchase_price_prefills_the_next_rfq(self):
        self._po(5, 25)
        self._po(5, 28)
        template = self.onion.product_tmpl_id
        template.invalidate_recordset()
        self.assertEqual((template.last_purchase_price, template.last_purchase_partner_id), (28, self.vendor))
        self.assertEqual(self.vendor.vendor_price_count, 2)
        # The next RFQ proposes the last price paid.
        with Form(self.env['purchase.order']) as rfq:
            rfq.partner_id = self.vendor
            with rfq.order_line.new() as line:
                line.product_id = self.onion
                line.product_qty = 3
                self.assertEqual(line.price_unit, 28)

    def test_vendor_performance_report(self):
        other = self.env['res.partner'].create({'name': 'City Veg', 'supplier_rank': 1})
        self._receive(self._po(10, 20), accepted=8, rejected=2)             # Green Farms at 20
        self._receive(self._po(10, 30, partner=other), accepted=10)          # City Veg at 30
        self.vendor.vendor_service_rating = 'good'
        report = self.env['masters.vendor.performance'].create({})
        report.action_view()
        rows = {line.partner_id: line for line in report.line_ids}
        green, city = rows[self.vendor], rows[other]
        self.assertEqual((green.order_count, green.order_value), (1, 200))
        self.assertEqual((green.rejected_qty, green.quality_rate, green.quality_rating), (2, 80, 'poor'))
        self.assertEqual(green.service_rating, 'good')
        # Market rate 25 for onions: Green Farms 20% cheaper, City Veg 20% dearer.
        self.assertAlmostEqual(green.price_variance, -20.0, places=1)
        self.assertAlmostEqual(city.price_variance, 20.0, places=1)
        self.assertEqual(city.on_time_rate, 100)

    # ------------------------------------------------------------------
    # Customers
    # ------------------------------------------------------------------

    def test_institutional_customer_needs_approval(self):
        school = self.env['res.partner'].with_user(self.salesman).create({
            'name': 'Santhigiri School', 'is_company': True, 'customer_type': 'institutional',
        })
        self.assertEqual(school.customer_approval, 'to_approve')
        walk_in = self.env['res.partner'].with_user(self.salesman).create({'name': 'Walk-in', 'customer_type': 'walk_in'})
        self.assertEqual(walk_in.customer_approval, 'approved')
        order = self.env['sale.order'].create({
            'partner_id': school.id,
            'order_line': [fields.Command.create({'product_id': self.onion.id, 'product_uom_qty': 1, 'price_unit': 40})],
        })
        with self.assertRaisesRegex(UserError, 'waiting for a Sales Manager'):
            order.action_confirm()
        with self.assertRaisesRegex(UserError, 'Only a Sales Manager'):
            school.with_user(self.salesman).action_customer_approve()
        school.with_user(self.sales_manager).action_customer_approve()
        self.assertEqual(school.customer_approved_by_id, self.sales_manager)
        order.action_confirm()
        self.assertEqual(order.state, 'sale')
        # A salesman turning a walk-in into an Ashram department sends it back for approval.
        walk_in.with_user(self.salesman).customer_type = 'ashram'
        self.assertEqual(walk_in.customer_approval, 'to_approve')

    def test_credit_limit_needs_approval(self):
        self.env.company.account_use_credit_limit = True
        customer = self.env['res.partner'].create({'name': 'Hospital Canteen', 'credit_limit': 1000})
        order = self.env['sale.order'].create({
            'partner_id': customer.id, 'user_id': self.salesman.id,
            'order_line': [fields.Command.create({'product_id': self.onion.id, 'product_uom_qty': 30,
                                                  'price_unit': 50, 'tax_ids': [(5, 0, 0)]})],
        })
        self.assertTrue(order.partner_credit_warning)
        with self.assertRaisesRegex(UserError, 'over the credit limit'):
            order.action_confirm()
        order.with_user(self.salesman).action_request_credit_approval()
        self.assertEqual(order.credit_approval_state, 'to_approve')
        with self.assertRaisesRegex(UserError, 'Only a Sales Manager'):
            order.with_user(self.salesman).action_approve_credit()
        order.with_user(self.sales_manager).action_approve_credit()
        # Adding to the order after approval needs approval again.
        order.order_line.write({'product_uom_qty': 40, 'price_unit': 50})
        with self.assertRaisesRegex(UserError, 'over the credit limit'):
            order.action_confirm()
        order.with_user(self.sales_manager).action_approve_credit()
        order.action_confirm()
        self.assertEqual((order.state, order.credit_approved_amount), ('sale', 2000))

    # ------------------------------------------------------------------
    # Governance
    # ------------------------------------------------------------------

    def test_duplicates(self):
        self.vendor.vat = '32AABCU9603R1ZM'
        # Its own contacts share the GSTIN.
        self.env['res.partner'].create({'name': 'Accounts', 'parent_id': self.vendor.id})
        with self.assertRaisesRegex(ValidationError, 'already used by Green Farms'):
            self.env['res.partner'].create({'name': 'Green Farm Pvt', 'is_company': True, 'vat': '32aabcu9603r1zm'})

        self.onion.default_code = 'VEG-ONION'
        with self.assertRaisesRegex(ValidationError, 'already used by'):
            self.env['product.product'].create({'name': 'Red Onion', 'default_code': 'VEG-ONION'})

        with Form(self.env['res.partner']) as partner:
            partner.company_type = 'company'
            partner.name = 'green farms'          # warned, not refused
        with Form(self.env['product.template']) as item:
            item.name = 'ONION'
