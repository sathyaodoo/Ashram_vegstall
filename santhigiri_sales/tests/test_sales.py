# -*- coding: utf-8 -*-
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


@tagged('post_install', '-at_install')
class TestSales(TransactionCase):
    """BRS 6: price basis, customer-type price lists, discount approval."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.env.user.group_ids |= cls.env.ref('sale.group_discount_per_so_line') \
            | cls.env.ref('product.group_product_pricelist')
        cls.tax_incl = cls.env['account.tax'].create({
            'name': 'GST 5% Incl (test)', 'amount': 5, 'price_include_override': 'tax_included'})
        cls.tax_excl = cls.env['account.tax'].create({
            'name': 'GST 18% (test)', 'amount': 18, 'price_include_override': 'tax_excluded'})
        cls.ghee = cls.env['product.product'].create({
            'name': 'Ghee 500 ml', 'list_price': 280, 'supermarket_mrp': 310,
            'taxes_id': [Command.set(cls.tax_incl.ids)]})
        cls.soap = cls.env['product.product'].create({
            'name': 'Herbal Soap', 'list_price': 50, 'supermarket_mrp': 59,
            'taxes_id': [Command.set(cls.tax_excl.ids)]})
        cls.rice = cls.env['product.product'].create({'name': 'Rice 1 kg', 'list_price': 60, 'taxes_id': False})
        cls.customer = cls.env['res.partner'].create({'name': 'Walk-in Buyer'})
        cls.salesman = new_test_user(cls.env, login='sl_sales', groups='sales_team.group_sale_salesman')
        cls.sales_manager = new_test_user(cls.env, login='sl_mgr', groups='sales_team.group_sale_manager')
        cls.env.company.sales_discount_limit = 10

    def _order(self, basis='sales_price', partner=None):
        form = Form(self.env['sale.order'])
        form.partner_id = partner or self.customer
        form.price_basis = basis
        form.user_id = self.salesman
        for product in (self.ghee, self.soap, self.rice):
            with form.order_line.new() as line:
                line.product_id = product
        return form.save()

    def test_price_basis_mrp(self):
        order = self._order()
        self.assertEqual(order.order_line.mapped('price_unit'), [280, 50, 60])
        order = self._order('mrp')
        ghee, soap, rice = order.order_line
        self.assertEqual(ghee.price_unit, 310, 'GST included: MRP as is')
        self.assertAlmostEqual(soap.price_total, 59, places=2, msg='GST on top: customer still pays the MRP')
        self.assertEqual(rice.price_unit, 60, 'no MRP: sales price')
        # Switching back reprices the lines.
        with Form(order) as form:
            form.price_basis = 'sales_price'
        self.assertEqual(order.order_line.mapped('price_unit'), [280, 50, 60])

    def test_customer_type_pricelist(self):
        institutional = self.env['product.pricelist'].create({
            'name': 'Institutional Rates', 'customer_type': 'institutional',
            'item_ids': [Command.create({'applied_on': '0_product_variant', 'product_id': self.rice.id,
                                         'compute_price': 'fixed', 'fixed_price': 55}),
                         Command.create({'applied_on': '0_product_variant', 'product_id': self.rice.id,
                                         'min_quantity': 50, 'compute_price': 'fixed', 'fixed_price': 52})],
        })
        school = self.env['res.partner'].create({'name': 'Ashram School', 'customer_type': 'institutional'})
        self.assertEqual(school.property_product_pricelist, institutional)
        self.assertNotEqual(self.customer.property_product_pricelist, institutional)
        form = Form(self.env['sale.order'])
        form.partner_id = school
        with form.order_line.new() as line:
            line.product_id = self.rice
            line.product_uom_qty = 10
        with form.order_line.new() as line:
            line.product_id = self.rice
            line.product_uom_qty = 50
        order = form.save()
        self.assertEqual(order.pricelist_id, institutional)
        self.assertEqual(order.order_line.mapped('price_unit'), [55, 52], 'bulk rate from 50 units')
        # A customer's own price list wins over the type's.
        own = self.env['product.pricelist'].create({'name': 'School Contract'})
        school.property_product_pricelist = own
        self.assertEqual(school.property_product_pricelist, own)

    def test_discount_needs_approval(self):
        order = self._order()
        order.order_line[0].discount = 10
        self.assertFalse(order.sales_discount_needs_approval, 'at the limit: no approval')
        order.order_line[1].discount = 15
        self.assertTrue(order.sales_discount_needs_approval)
        self.assertIn('Herbal Soap: 15', order.sales_discount_exceptions)
        with self.assertRaisesRegex(UserError, 'discounts above the limit'):
            order.with_user(self.salesman).action_confirm()
        order.with_user(self.salesman).action_request_discount_approval()
        self.assertEqual(order.discount_approval_state, 'to_approve')
        self.assertTrue(order.activity_ids)
        with self.assertRaisesRegex(UserError, 'Only a Sales Manager'):
            order.with_user(self.salesman).action_approve_discount()
        order.with_user(self.sales_manager).action_approve_discount()
        self.assertEqual((order.discount_approval_state, order.discount_approved_by_id),
                         ('approved', self.sales_manager))
        self.assertFalse(order.activity_ids)
        # A bigger discount after the approval asks again.
        order.order_line[1].discount = 20
        self.assertTrue(order.sales_discount_needs_approval)
        with self.assertRaisesRegex(UserError, 'discounts above the limit'):
            order.action_confirm()
        order.with_user(self.sales_manager).action_approve_discount()
        order.action_confirm()
        self.assertEqual(order.state, 'sale')

    def test_discount_limit_setting(self):
        self.env.company.sales_discount_limit = 25
        order = self._order()
        order.order_line[0].discount = 20
        self.assertFalse(order.sales_discount_needs_approval)
        order.action_confirm()
        self.assertEqual(order.state, 'sale')
