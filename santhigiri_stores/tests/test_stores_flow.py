# -*- coding: utf-8 -*-
from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


@tagged('post_install', '-at_install')
class TestStoresFlow(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.main_store = cls.env['stock.location']._get_main_store()
        cls.kitchen = cls.env.ref('santhigiri_stores.location_kitchen')
        cls.juice = cls.env.ref('santhigiri_stores.location_juice')
        cls.vendor = cls.env['res.partner'].create({'name': 'Rice Traders', 'supplier_rank': 1})
        cls.rice = cls.env['product.product'].create({
            'name': 'Rice', 'is_storable': True, 'purchase_ok': True,
            'standard_price': 50.0,
        })
        cls.sugar = cls.env['product.product'].create({
            'name': 'Sugar', 'is_storable': True, 'purchase_ok': True,
            'standard_price': 40.0,
        })
        cls.env['stock.quant']._update_available_quantity(cls.rice, cls.main_store, 5.0)

        cls.chef = new_test_user(
            cls.env, login='chef', groups='santhigiri_stores.group_stores_department_user',
        )
        cls.chef.stores_department_ids = cls.kitchen
        cls.keeper = new_test_user(
            cls.env, login='keeper', groups='santhigiri_stores.group_stores_keeper',
        )
        cls.officer = new_test_user(
            cls.env, login='officer', groups='santhigiri_stores.group_stores_purchase_officer',
        )

    def _requisition(self, department, product, qty):
        return self.env['stores.requisition'].create({
            'department_id': department.id,
            'line_ids': [fields.Command.create({'product_id': product.id, 'requested_qty': qty})],
        })

    def _indent(self, department, lines):
        return self.env['stores.indent'].create({
            'department_id': department.id,
            'purpose': 'Weekly menu',
            'line_ids': [
                fields.Command.create({'product_id': p.id, 'product_qty': q})
                for p, q in lines
            ],
        })

    def _issue(self, requisition):
        wizard = self.env['stores.requisition.issue'].with_context(
            default_requisition_id=requisition.id,
        ).create({})
        wizard.action_issue()

    def test_numbering_uses_financial_year(self):
        indent = self._indent(self.kitchen, [(self.rice, 1)])
        self.assertRegex(indent.name, r'^IND/\d\d-\d\d/\d{4}$')

    def test_requisition_issue_and_shortfall(self):
        requisition = self._requisition(self.kitchen, self.rice, 8)
        requisition.action_submit()
        requisition.action_approve()
        line = requisition.line_ids
        self.assertEqual(line.available_qty, 5)
        self.assertEqual(line.shortfall_qty, 3)

        self._issue(requisition)
        self.assertEqual(requisition.state, 'part_issued')
        self.assertEqual(line.issued_qty, 5)
        self.assertEqual(requisition.picking_ids.picking_type_id.stores_kind, 'issue')
        self.assertEqual(self.rice.with_context(location=self.kitchen.id).qty_available, 5)

        requisition.action_create_shortfall_indent()
        indent = requisition.indent_ids
        self.assertEqual(indent.line_ids.product_qty, 3)
        self.assertEqual(indent.department_id, self.kitchen)
        self.assertEqual(line.shortfall_qty, 0, 'Pressing again must not order twice')
        with self.assertRaises(UserError):
            requisition.action_create_shortfall_indent()

    def test_department_user_sees_own_department_only(self):
        mine = self._requisition(self.kitchen, self.rice, 1)
        other = self._requisition(self.juice, self.rice, 1)
        visible = self.env['stores.requisition'].with_user(self.chef).search([])
        self.assertIn(mine, visible)
        self.assertNotIn(other, visible)

    def test_multi_level_approval(self):
        self.env['stores.approval.rule'].create({
            'name': 'Manager above 1000', 'sequence': 20, 'min_amount': 1000,
            'group_id': self.env.ref('santhigiri_stores.group_stores_manager').id,
        })
        indent = self._indent(self.kitchen, [(self.rice, 10)]).with_user(self.chef)
        indent.action_submit()
        self.assertEqual(len(indent.approval_ids), 1, 'Below 1000 only one step applies')

        big = self._indent(self.kitchen, [(self.rice, 100)])
        big.with_user(self.chef).action_submit()
        self.assertEqual(len(big.approval_ids), 2)
        self.assertEqual(big.next_approval_id.display_name,
                         big.next_approval_id.group_id.name, 'Banner names the approver group')

        big.with_user(self.officer).action_approve()
        self.assertEqual(big.state, 'submitted', 'Second level still pending')
        with self.assertRaises(UserError):
            big.with_user(self.officer).action_approve()
        big.action_approve()  # admin is Stores Manager
        self.assertEqual(big.state, 'approved')

    def test_indent_reason_and_cost_centre(self):
        plan = self.env['account.analytic.plan'].create({'name': 'Cost Centres'})
        kitchen_cc = self.env['account.analytic.account'].create({'name': 'Kitchen', 'plan_id': plan.id})
        juice_cc = self.env['account.analytic.account'].create({'name': 'Juice', 'plan_id': plan.id})
        self.kitchen.stores_analytic_account_id = kitchen_cc
        self.juice.stores_analytic_account_id = juice_cc
        kitchen = self._indent(self.kitchen, [(self.rice, 30)])
        juice = self._indent(self.juice, [(self.rice, 10)])
        self.assertEqual((kitchen.analytic_account_id, juice.analytic_account_id), (kitchen_cc, juice_cc))
        kitchen.purpose = ' '
        with self.assertRaisesRegex(UserError, 'Give the reason'):
            kitchen.action_submit()
        kitchen.purpose = 'Onam week'
        (kitchen | juice).action_submit()
        (kitchen | juice).action_approve()
        wizard = self.env['stores.indent.make.po'].with_context(
            active_model='stores.indent', active_ids=(kitchen | juice).ids,
        ).create({'partner_id': self.vendor.id})
        wizard.action_select_all()
        order = self.env['purchase.order'].browse(wizard.action_create_purchase_order()['res_id'])
        # One rice line, charged 75 / 25 to the two cost centres.
        self.assertEqual(order.order_line.analytic_distribution, {str(kitchen_cc.id): 75.0, str(juice_cc.id): 25.0})

    def test_cannot_approve_own_indent(self):
        indent = self._indent(self.kitchen, [(self.rice, 1)])
        indent.with_user(self.officer).action_submit()
        with self.assertRaises(UserError):
            indent.with_user(self.officer).action_approve()

    def test_merge_order_receive_and_trim(self):
        kitchen = self._indent(self.kitchen, [(self.rice, 10), (self.sugar, 4)])
        juice = self._indent(self.juice, [(self.rice, 6)])
        (kitchen | juice).action_submit()
        (kitchen | juice).action_approve()

        wizard = self.env['stores.indent.make.po'].with_context(
            active_model='stores.indent', active_ids=(kitchen | juice).ids,
        ).create({'partner_id': self.vendor.id})
        wizard.line_ids.filtered(lambda l: l.product_id == self.rice).selected = True
        action = wizard.action_create_purchase_order()
        order = self.env['purchase.order'].browse(action['res_id'])

        rice_line = order.order_line
        self.assertEqual(len(rice_line), 1, 'Same item from two departments is one line')
        self.assertEqual(rice_line.product_qty, 16)
        self.assertEqual(len(rice_line.allocation_ids), 2)
        self.assertFalse(rice_line.department_id, 'Mixed line names no single department')
        self.assertEqual(order.department_ids, self.kitchen | self.juice)
        self.assertEqual(juice.state, 'po_created')
        self.assertEqual(kitchen.state, 'part_po', 'Sugar is still to order')
        self.assertRegex(order.name, r'^PO-%s-\d{4}$' % fields.Date.context_today(order).strftime('%Y%m%d'))
        po_name = order.name

        # Cutting the line gives way from the latest allocation first.
        rice_line.product_qty = 12
        self.assertEqual(juice.line_ids.pending_qty, 4)
        self.assertEqual(juice.state, 'part_po')

        order.button_confirm()
        self.assertEqual(order.state, 'purchase')
        self.assertEqual(order.name, po_name, 'BRS 5.2: the number stays once confirmed')
        receipt = order._stores_create_grn()
        self.assertRegex(receipt.name, r'^REC/')
        move = receipt.move_ids
        move.quantity = 13
        with self.assertRaises(ValidationError):
            receipt.button_validate()

        move.write({'quantity': 10, 'stores_rejected_qty': 2, 'stores_reject_reason': 'Wet bags'})
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        self.assertEqual(receipt.state, 'done')
        self.assertEqual(rice_line.qty_received, 10)
        self.assertEqual(rice_line.stores_pending_qty, 2)
        self.assertEqual(self.rice.with_context(location=self.main_store.id).qty_available, 15)

        # Cancelling the order puts the Indents back to Approved.
        order2 = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [fields.Command.create({'product_id': self.sugar.id, 'product_qty': 1})],
        })
        self.env['stores.indent.allocation'].create({
            'indent_line_id': kitchen.line_ids.filtered(lambda l: l.product_id == self.sugar).id,
            'purchase_line_id': order2.order_line.id,
            'product_qty': 1,
        })
        order2.button_cancel()
        self.assertEqual(kitchen.line_ids.filtered(lambda l: l.product_id == self.sugar).ordered_qty, 0)

    def test_make_po_wizard_through_form(self):
        """Unticked lines and an RFQ's readonly header survive a client save."""
        # Vendor picker leaves out patients and other plain contacts.
        patient = self.env['res.partner'].create({'name': '7012201585'})
        Wizard = self.env['stores.indent.make.po']
        vendors = self.env['res.partner'].search(Wizard._fields['partner_id'].domain)
        self.assertIn(self.vendor, vendors)
        self.assertNotIn(patient, vendors)

        rice = self._indent(self.kitchen, [(self.rice, 6)])
        sugar = self._indent(self.juice, [(self.sugar, 4)])
        (rice | sugar).action_submit()
        (rice | sugar).action_approve()

        with Form(self.env['stores.indent.make.po'].with_context(
            active_model='stores.indent', active_ids=(rice | sugar).ids,
        )) as wizard_form:
            wizard_form.partner_id = self.vendor
            with wizard_form.line_ids.edit(0) as line:
                line.selected = True
        wizard = wizard_form.record
        self.assertEqual(sorted(wizard.line_ids.mapped('product_qty')), [4, 6])
        order = self.env['purchase.order'].browse(
            wizard.action_create_purchase_order()['res_id'])
        self.assertEqual(len(order.order_line), 1)

        with Form(self.env['stores.indent.make.po'].with_context(
            default_order_id=order.id,
        )) as wizard_form:
            pending = (rice | sugar).filtered(lambda indent: indent.state == 'approved')
            wizard_form.indent_ids.add(pending)
            with wizard_form.line_ids.edit(0) as line:
                line.selected = True
        wizard_form.record.action_create_purchase_order()
        self.assertEqual(len(order.order_line), 2)
        self.assertEqual(wizard_form.record.partner_id, self.vendor)

    def test_po_reject_and_revise_need_reason(self):
        self.env.company.write({'po_double_validation': 'two_step', 'po_double_validation_amount': 0})
        order = self.env['purchase.order'].with_user(self.officer).create({
            'partner_id': self.vendor.id,
            'order_line': [fields.Command.create({'product_id': self.rice.id, 'product_qty': 1, 'price_unit': 50})],
        })
        order.button_confirm()
        self.assertEqual(order.state, 'to approve')
        with self.assertRaises(UserError):
            order.action_stores_reject(reason='nope')  # still the officer
        order = order.with_env(self.env)  # admin: Purchase Manager
        with self.assertRaises(UserError):
            order.action_stores_reject(reason='  ')
        order.action_stores_reject(reason='Price too high')
        self.assertEqual(order.state, 'draft')
        self.assertEqual(order.stores_reject_reason, 'Price too high')

    def test_local_purchase_bill_check(self):
        self.env['ir.config_parameter'].set_param('santhigiri_stores.bill_date_tolerance_days', '1')
        with self.assertRaises(ValidationError):
            self.env['purchase.order'].create({
                'partner_id': self.vendor.id, 'purchase_type': 'local',
            })
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id, 'purchase_type': 'local',
            'bill_date': fields.Date.today(),
        })
        self.assertRegex(order.name, r'^PO-\d{8}-\d{4}$')
        with self.assertRaises(ValidationError):
            order.bill_date = fields.Date.add(fields.Date.today(), days=-5)

    def test_department_return(self):
        self.env['stock.quant']._update_available_quantity(self.sugar, self.kitchen, 3.0)
        form = Form(self.env['stores.department.return'])
        form.department_id = self.kitchen
        form.reason = 'Surplus'
        with form.line_ids.new() as line:
            line.product_id = self.sugar
            line.product_qty = 2
        action = form.save().action_return()
        picking = self.env['stock.picking'].browse(action['res_id'])
        self.assertEqual(picking.state, 'done')
        self.assertEqual(picking.picking_type_id.stores_kind, 'return')
        self.assertEqual(self.sugar.with_context(location=self.kitchen.id).qty_available, 1)
        self.assertEqual(self.sugar.with_context(location=self.main_store.id).qty_available, 2)

    def test_reordering_rule_raises_indent(self):
        orderpoint = self.env['stock.warehouse.orderpoint'].create({
            'product_id': self.sugar.id,
            'location_id': self.main_store.id,
            'product_min_qty': 10,
            'product_max_qty': 20,
            'trigger': 'manual',
            'stores_auto_indent': True,
        })
        self.env['stock.warehouse.orderpoint']._cron_stores_create_indents()
        line = self.env['stores.indent.line'].search([('product_id', '=', self.sugar.id)])
        self.assertEqual(line.product_qty, 20)
        self.assertEqual(line.department_id, self.main_store)
        # Running again does not double up while the first Indent is open.
        self.env['stock.warehouse.orderpoint']._cron_stores_create_indents()
        self.assertEqual(self.env['stores.indent.line'].search_count([('product_id', '=', self.sugar.id)]), 1)
        self.assertTrue(orderpoint)

    def test_item_ledger(self):
        requisition = self._requisition(self.kitchen, self.rice, 4)
        requisition.action_submit()
        requisition.action_approve()
        self._issue(requisition)
        self.env['stock.warehouse.orderpoint'].create({
            'product_id': self.rice.id, 'location_id': self.kitchen.id,
            'product_min_qty': 10, 'product_max_qty': 20, 'trigger': 'manual',
        })
        ledger = self.env['stores.item.ledger']

        kitchen = ledger.get_ledger({'location_id': self.kitchen.id})
        row = next(r for r in kitchen['rows'] if r['id'] == self.rice.id)
        self.assertEqual((row['receipt'], row['issue'], row['closing']), (4, 0, 4))
        self.assertEqual(row['status'], 'low', 'Below the 10 minimum of its reordering rule')

        store = ledger.get_ledger({'location_id': self.main_store.id})
        row = next(r for r in store['rows'] if r['id'] == self.rice.id)
        self.assertEqual(row['issue'], 4)

        moves = ledger.get_movements(self.rice.id, {'location_id': self.kitchen.id})
        self.assertEqual([line['kind'] for line in moves['lines']], ['issue_in'])
        self.assertEqual(moves['closing'], 4)

        # A Department User reads only the departments on their user.
        config = ledger.with_user(self.chef).get_config()
        self.assertEqual([loc['id'] for loc in config['locations']], [self.kitchen.id])
        other = ledger.with_user(self.chef).get_ledger({'location_id': self.main_store.id})
        self.assertEqual(other['meta']['location_name'], 'All Stores Locations',
                         'An unlisted location falls back to their own scope')

    def test_below_minimum_and_short_received(self):
        low = self.env['stock.warehouse.orderpoint'].create({
            'product_id': self.rice.id, 'location_id': self.main_store.id,
            'product_min_qty': 10, 'product_max_qty': 20, 'trigger': 'manual',
        })
        fine = self.env['stock.warehouse.orderpoint'].create({
            'product_id': self.rice.id, 'location_id': self.kitchen.id,
            'product_min_qty': 0, 'product_max_qty': 5, 'trigger': 'manual',
        })
        below = self.env['stock.warehouse.orderpoint'].search([('stores_below_min', '=', True)])
        self.assertIn(low, below)
        self.assertNotIn(fine, below)

        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [fields.Command.create({'product_id': self.sugar.id, 'product_qty': 10})],
        })
        order.button_confirm()
        self.assertFalse(order.picking_ids)                 # no receipt until a GRN
        order._stores_create_grn({order.order_line: 4})
        order.picking_ids.with_context(
            skip_backorder=True, picking_ids_not_to_backorder=order.picking_ids.ids,
        ).button_validate()
        short = self.env['purchase.order.line'].search([
            ('qty_received', '>', 0), ('stores_pending_qty', '>', 0),
        ])
        self.assertIn(order.order_line, short)

    def test_grn_from_purchase_order(self):
        """No receipt at confirmation; Create GRN receives what arrived, the rest stays pending."""
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [fields.Command.create({'product_id': self.sugar.id, 'product_qty': 10})],
        })
        order.button_confirm()
        line = order.order_line
        self.assertFalse(order.picking_ids)
        self.assertTrue(order.stores_grn_pending)
        # The wizard: product, demand, quantity (all pending by default).
        action = order.action_stores_create_grn()
        wizard = self.env['stores.grn.wizard'].browse(action['res_id'])
        self.assertEqual((wizard.line_ids.product_id, wizard.line_ids.demand, wizard.line_ids.quantity),
                         (self.sugar, 10.0, 10.0))
        wizard.line_ids.quantity = 6
        grn = self.env['stock.picking'].browse(wizard.action_confirm()['res_id'])
        self.assertEqual(grn.purchase_id, order)
        self.assertTrue(grn.name.startswith('REC/'))
        self.assertEqual((grn.move_ids.product_uom_qty, grn.move_ids.quantity), (6.0, 6.0))
        self.assertEqual(line._stores_grn_pending_qty(), 4.0)
        # Billable before the GRN is validated: the GRN quantity.
        self.assertEqual((line.qty_to_invoice, order.invoice_status), (6.0, 'to invoice'))
        order.action_create_invoice()
        self.assertEqual(order.invoice_ids.invoice_line_ids.quantity, 6.0)
        self.assertEqual((line.qty_to_invoice, order.invoice_status), (0.0, 'invoiced'))
        # Never more than is still to receive, even across GRNs.
        with self.assertRaises(UserError):
            order._stores_create_grn({line: 5})
        # Short delivery: 5 accepted of 6, no backorder - the balance stays on the order.
        grn.move_ids.quantity = 5
        grn.button_validate()
        self.assertEqual(grn.state, 'done')
        self.assertEqual(len(order.picking_ids), 1)
        self.assertEqual(line.qty_received, 5.0)
        self.assertEqual(line._stores_grn_pending_qty(), 5.0)
        self.assertEqual(line.qty_to_invoice, -1.0)        # billed 6, received 5: credit note due
        # More ordered later: still no receipt by itself.
        line.product_qty = 12
        self.assertEqual(len(order.picking_ids), 1)
        self.assertEqual(line._stores_grn_pending_qty(), 7.0)
        order._stores_create_grn().button_validate()
        self.assertEqual(line.qty_received, 12.0)
        self.assertFalse(order.stores_grn_pending)
        with self.assertRaises(UserError):
            order.action_stores_create_grn()

    def test_direct_po_department(self):
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'department_ids': [fields.Command.set(self.kitchen.ids)],
            'order_line': [fields.Command.create({'product_id': self.sugar.id, 'product_qty': 1})],
        })
        self.assertEqual(order.department_ids, self.kitchen)
        self.assertEqual(order.order_line.department_id, self.kitchen)

    def test_stock_ageing(self):
        old = self._requisition(self.kitchen, self.rice, 3)
        old.action_submit()
        old.action_approve()
        self._issue(old)
        hundred_days_ago = fields.Datetime.subtract(fields.Datetime.now(), days=100)
        old.picking_ids.move_ids.move_line_ids.write({'date': hundred_days_ago})
        new = self._requisition(self.kitchen, self.rice, 2)
        new.action_submit()
        new.action_approve()
        self._issue(new)

        ageing = self.env['stores.stock.ageing'].create({
            'product_ids': [fields.Command.set(self.rice.ids)],
        })
        rows = {row['location']: row for row in ageing._compute_ageing()}
        kitchen = rows[self.kitchen]
        self.assertEqual(kitchen['quantity'], 5)
        self.assertEqual((kitchen['qty_0_30'], kitchen['qty_91_180']), (2, 3),
                         'The latest issue covers the newest stock first')
        self.assertEqual(kitchen['oldest_age'], 100)
        self.assertEqual(kitchen['value'], 250)
        self.assertNotIn(self.main_store, rows, 'Everything left the Main Store')

        # Opened from the item form; a Department User sees own departments only.
        action = self.rice.product_tmpl_id.with_user(self.chef).action_open_stock_ageing()
        lines = self.env['stores.stock.ageing.line'].search(action['domain'])
        self.assertEqual(lines.location_id, self.kitchen)
        self.assertEqual(lines.qty_91_180, 3)

        # The menu opens the list straight away.
        menu = self.env['stores.stock.ageing'].action_open_ageing()
        self.assertTrue(self.env['stores.stock.ageing.line'].search(menu['domain']))
