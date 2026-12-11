# -*- coding: utf-8 -*-
from odoo import fields
from odoo.tests import TransactionCase, tagged
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


@tagged('post_install', '-at_install')
class TestStoresAlternatives(TransactionCase):
    """BRS P-03 / P-04: one Indent, quotes from several vendors, compare,
    order from the chosen one - the Indent follows the order placed."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.kitchen = cls.env.ref('santhigiri_stores.location_kitchen')
        Partner = cls.env['res.partner']
        cls.vendor_a = Partner.create({'name': 'Agro A', 'supplier_rank': 1})
        cls.vendor_b = Partner.create({'name': 'Agro B', 'supplier_rank': 1})
        cls.vendor_c = Partner.create({'name': 'Agro C', 'supplier_rank': 1})
        Product = cls.env['product.product']
        cls.rice = Product.create({'name': 'Rice', 'is_storable': True, 'purchase_ok': True, 'standard_price': 50})
        cls.oil = Product.create({'name': 'Oil', 'is_storable': True, 'purchase_ok': True, 'standard_price': 150})

    def _indent_to_rfqs(self):
        indent = self.env['stores.indent'].create({
            'department_id': self.kitchen.id, 'purpose': 'Festival lunch',
            'line_ids': [fields.Command.create({'product_id': self.rice.id, 'product_qty': 10}),
                         fields.Command.create({'product_id': self.oil.id, 'product_qty': 4})],
        })
        indent.action_submit()
        indent.action_approve()
        wizard = self.env['stores.indent.make.po'].with_context(
            active_model='stores.indent', active_ids=indent.ids,
        ).create({'partner_id': self.vendor_a.id,
                  'alternative_partner_ids': [fields.Command.set((self.vendor_b | self.vendor_c).ids)]})
        wizard.action_select_all()
        order_a = self.env['purchase.order'].browse(wizard.action_create_purchase_order()['res_id'])
        alternatives = order_a.alternative_po_ids - order_a
        self.assertEqual(alternatives.partner_id, self.vendor_b | self.vendor_c)
        self.assertEqual(indent.state, 'po_created')
        prices = {self.vendor_a: (52, 160), self.vendor_b: (48, 170), self.vendor_c: (55, 140)}
        for order in order_a | alternatives:
            rice, oil = prices[order.partner_id]
            order.order_line.filtered(lambda l: l.product_id == self.rice).price_unit = rice
            order.order_line.filtered(lambda l: l.product_id == self.oil).price_unit = oil
        return indent, order_a, alternatives

    def test_comparative_statement_marks_the_lowest_rate(self):
        _indent, order_a, _alternatives = self._indent_to_rfqs()
        data = order_a._stores_comparison()
        self.assertEqual(len(data['orders']), 3)
        best = {row['product']: row['best'] for row in data['rows']}
        self.assertEqual(best, {self.rice: 48, self.oil: 140})
        html, _type = self.env['ir.actions.report']._render_qweb_html(
            'santhigiri_stores.action_report_comparative_statement', order_a.ids)
        self.assertIn(b'COMPARATIVE STATEMENT', html)
        self.assertIn(b'Agro C', html)

    def test_indent_follows_the_vendor_chosen(self):
        indent, order_a, alternatives = self._indent_to_rfqs()
        order_b = alternatives.filtered(lambda o: o.partner_id == self.vendor_b)
        order_c = alternatives - order_b
        # Rice from B, oil from C: "Choose" clears the others' lines.
        order_b.order_line.filtered(lambda l: l.product_id == self.rice).action_choose()
        order_c.order_line.filtered(lambda l: l.product_id == self.oil).action_choose()
        # Confirm B and cancel the open alternatives (A; C is kept for oil).
        warning = order_b.button_confirm()
        self.env['purchase.requisition.alternative.warning'].with_context(warning['context']).create({}) \
            .action_keep_alternatives()
        order_c.with_context(skip_alternative_check=True).button_confirm()
        order_a.button_cancel()

        self.assertEqual((order_b.state, order_c.state, order_a.state), ('purchase', 'purchase', 'cancel'))
        rice_line, oil_line = indent.line_ids.sorted(lambda l: l.product_id != self.rice)
        self.assertEqual(rice_line.allocation_ids.purchase_line_id.order_id, order_b)
        self.assertEqual(oil_line.allocation_ids.purchase_line_id.order_id, order_c)
        self.assertEqual(indent.state, 'po_created', 'Ordered from B and C: nothing re-opened')
        self.assertEqual(indent.purchase_order_ids, order_b | order_c)

    def test_cancelling_alternatives_hands_the_indent_over(self):
        indent, order_a, alternatives = self._indent_to_rfqs()
        order_b = alternatives.filtered(lambda o: o.partner_id == self.vendor_b)
        warning = order_b.button_confirm()
        self.env['purchase.requisition.alternative.warning'].with_context(warning['context']).create({}) \
            .action_cancel_alternatives()
        self.assertEqual(order_b.state, 'purchase')
        self.assertEqual(order_a.state, 'cancel')
        self.assertEqual(indent.state, 'po_created')
        self.assertEqual(indent.purchase_order_ids, order_b)
