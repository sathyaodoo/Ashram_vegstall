# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .test_kitchen_pos import KitchenPosCommon


@tagged('post_install', '-at_install')
class TestKitchenOrderTypes(KitchenPosCommon):
    """Dine In / Takeaway / Swiggy / Zomato on the restaurant POS, parcel
    charges, and the Order Status screen at the pickup counter."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.types = cls.company._kitchen_order_types_setup()
        cls.dine_in = cls.types['dine_in']
        cls.takeaway = cls.types['takeaway']
        cls.swiggy = cls.types['online'].filtered(lambda p: p.name == 'Swiggy')
        cls.zomato = cls.types['online'].filtered(lambda p: p.name == 'Zomato')
        cls.meals.parcel_charge = 10.0

    def _order(self, lines, preset, **extra):
        self.open_new_session()
        args = dict({'state': 'draft', 'preset_id': preset.id}, **extra)
        order = list(self._create_orders([{
            'pos_order_lines_ui_args': lines,
            'pos_order_ui_args': args,
            'payments': [],
        }]).values())[0]
        return order

    def _board(self):
        return self.env['pos.order'].with_company(self.company).kitchen_status_board_data()

    def test_setup(self):
        config = self.config
        self.assertTrue(config.use_presets)
        self.assertEqual(config.default_preset_id, self.dine_in)
        self.assertEqual(self.takeaway.name, 'Takeaway')
        self.assertEqual(self.takeaway.identification, 'name')
        self.assertTrue(self.takeaway.kitchen_parcel)
        self.assertTrue(self.takeaway.kitchen_status_board)
        self.assertFalse(self.dine_in.kitchen_status_board)
        for preset in self.swiggy | self.zomato:
            self.assertTrue(preset.kitchen_online)
            self.assertFalse(preset.kitchen_parcel)
            self.assertEqual(preset.kitchen_partner_id.name, preset.name)
            method = preset.kitchen_payment_method_ids
            self.assertEqual(method.name, preset.name)
            self.assertEqual(method.type, 'pay_later')
            self.assertIn(method, config.payment_method_ids)
        self.assertEqual(config.available_preset_ids,
                         self.dine_in | self.takeaway | self.swiggy | self.zomato)
        delivery = self.env.ref('pos_restaurant.pos_delivery_preset')
        self.assertNotIn(delivery, config.available_preset_ids)

        # Parcel Charges: loaded in the POS but not on the product grid.
        parcel = config.parcel_product_id
        self.assertEqual(parcel.default_code, 'PARCEL')
        self.assertEqual(parcel.type, 'service')
        self.assertIn(parcel, config._get_special_products())

        # Running it again changes nothing.
        again = self.company._kitchen_order_types_setup()
        self.assertEqual(again['online'], self.swiggy | self.zomato)
        self.assertEqual(again['parcel'], parcel)
        self.assertEqual(len(self.swiggy.kitchen_payment_method_ids), 1)

    def test_parcel_charge_loaded_in_pos(self):
        self.assertIn('parcel_charge', self.env['product.template']._load_pos_data_fields(self.config))
        fields_ = self.env['pos.preset']._load_pos_data_fields(self.config)
        for name in ('kitchen_parcel', 'kitchen_online', 'kitchen_partner_id', 'kitchen_payment_method_ids'):
            self.assertIn(name, fields_)

    def test_platform_customer_always_loaded(self):
        Partner = self.env['res.partner']
        domain = Partner._load_pos_data_domain({'pos.order': []}, self.config)
        partners = Partner.search(domain)
        self.assertIn(self.swiggy.kitchen_partner_id, partners)
        self.assertIn(self.zomato.kitchen_partner_id, partners)

    def test_online_order_on_kitchen_ticket(self):
        order = self._order([(self.dosa, 2)], self.swiggy, online_order_ref='SW1234')
        order.kitchen_send()
        ticket = self.env['kitchen.ticket'].search([('order_id', '=', order.id)])
        self.assertEqual(ticket.name, 'Swiggy SW1234')
        self.assertEqual(ticket.preset_id, self.swiggy)
        values = ticket._kitchen_display_values()
        self.assertEqual((values['order_type'], values['order_type_kind']), ('Swiggy', 'online'))

        # Dine-in tickets carry no label.
        table = self._order([(self.dosa, 1)], self.dine_in)
        table.kitchen_send()
        values = self.env['kitchen.ticket'].search([('order_id', '=', table.id)])._kitchen_display_values()
        self.assertEqual(values['order_type'], '')

    def test_takeaway_ticket_is_labelled(self):
        order = self._order([(self.dosa, 1)], self.takeaway, floating_order_name='Ravi')
        order.kitchen_send()
        ticket = self.env['kitchen.ticket'].search([('order_id', '=', order.id)])
        self.assertEqual(ticket.name, 'Ravi')
        values = ticket._kitchen_display_values()
        self.assertEqual((values['order_type'], values['order_type_kind']), ('Takeaway', 'parcel'))

    def test_status_board(self):
        takeaway = self._order([(self.dosa, 1), (self.juice_dish, 1)], self.takeaway, floating_order_name='Ravi')
        dine_in = self._order([(self.dosa, 1)], self.dine_in)
        not_sent = self._order([(self.dosa, 1)], self.takeaway, floating_order_name='Anu')
        takeaway.kitchen_send()
        dine_in.kitchen_send()

        board = self._board()
        self.assertEqual([o['id'] for o in board], takeaway.ids)
        self.assertEqual(board[0]['state'], 'preparing')
        self.assertEqual(board[0]['token'], takeaway.tracking_number)
        self.assertEqual((board[0]['order_type'], board[0]['detail']), ('Takeaway', 'Ravi'))
        self.assertNotIn(not_sent.id, [o['id'] for o in board])

        # Ready only when both the kitchen and the juice counter are ready.
        tickets = self.env['kitchen.ticket'].search([('order_id', '=', takeaway.id)])
        kitchen = tickets.filtered(lambda t: t.station == 'kitchen')
        kitchen.action_kitchen_next()
        kitchen.action_kitchen_next()
        self.assertEqual(self._board()[0]['state'], 'preparing')
        juice = tickets - kitchen
        juice.action_kitchen_next()
        juice.action_kitchen_next()
        board = self._board()
        self.assertEqual(board[0]['state'], 'ready')
        self.assertTrue(board[0]['date_ready'])

        # Picked up: off the screen; undo brings it back.
        takeaway.action_kitchen_picked_up()
        self.assertTrue(takeaway.kitchen_picked_up)
        self.assertEqual(self._board(), [])
        takeaway.action_kitchen_picked_up_undo()
        self.assertEqual([o['id'] for o in self._board()], takeaway.ids)

        # Ready and never picked up: gone after a while.
        tickets.date_ready = fields.Datetime.now() - timedelta(hours=3)
        self.assertEqual(self._board(), [])

    def test_status_board_skips_cancelled_tickets(self):
        order = self._order([(self.dosa, 1)], self.takeaway, floating_order_name='Ravi')
        order.kitchen_send()
        order.kitchen_send({'cancel_all': True})
        self.assertEqual(self._board(), [])

    def test_status_board_access(self):
        outsider = self.env['res.users'].create({
            'name': 'Accounts Clerk', 'login': 'clerk_status_board',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        with self.assertRaises(AccessError):
            self.env['pos.order'].with_user(outsider).kitchen_status_board_data()

    def test_sales_by_order_type(self):
        self.open_new_session()
        orders = self._create_orders([
            {'pos_order_lines_ui_args': [(self.meals, 1)], 'pos_order_ui_args': {'preset_id': self.takeaway.id}},
            {'pos_order_lines_ui_args': [(self.meals, 2)], 'pos_order_ui_args': {'preset_id': self.dine_in.id}},
        ])
        report = self.env['report.pos.order']
        report.invalidate_model()
        rows = report.search([('order_id', 'in', [o.id for o in orders.values()])])
        self.assertEqual(rows.mapped('preset_id'), self.takeaway | self.dine_in)
        totals = {g[0]: g[1] for g in report._read_group(
            [('order_id', 'in', [o.id for o in orders.values()])], ['preset_id'], ['product_qty:sum'])}
        self.assertEqual(totals[self.takeaway], 1)
        self.assertEqual(totals[self.dine_in], 2)


@tagged('post_install', '-at_install')
class TestKitchenCustomerPoints(KitchenPosCommon):
    """Customers by phone number at the counter and the points scheme."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.types = cls.company._kitchen_order_types_setup()
        cls.program = cls.company._kitchen_points_setup()
        cls.Partner = cls.env['res.partner']

    def test_find_customer_by_phone(self):
        meera = self.Partner.create({'name': 'Meera', 'phone': '+91 98470 12345'})
        for typed in ('9847012345', '98470 12345', '+919847012345', '09847012345'):
            self.assertEqual(self.Partner.kitchen_lookup_customer(typed)['id'], meera.id, typed)
        self.assertFalse(self.Partner.kitchen_lookup_customer('9847012399'))
        self.assertFalse(self.Partner.kitchen_lookup_customer('12345'))
        self.assertEqual(self.Partner.kitchen_find_or_create_customer('98470-12345', ''), meera.id)

        self.env['loyalty.card'].create({'program_id': self.program.id, 'partner_id': meera.id, 'points': 150})
        self.assertEqual(self.Partner.kitchen_lookup_customer('9847012345')['points'], 150)

    def test_new_customer_registered(self):
        new_id = self.Partner.kitchen_find_or_create_customer('90000 00001', ' Anu ')
        anu = self.Partner.browse(new_id)
        self.assertEqual((anu.name, anu.phone, anu.customer_rank), ('Anu', '90000 00001', 1))
        self.assertEqual(anu.customer_type, 'registered')
        with self.assertRaises(UserError):
            self.Partner.kitchen_find_or_create_customer('9000000002', '')
        with self.assertRaises(UserError):
            self.Partner.kitchen_find_or_create_customer('12345', 'Short')

    def test_points_scheme_setup(self):
        program = self.program
        self.assertEqual(program.program_type, 'loyalty')
        self.assertTrue(program.pos_whole_points)
        self.assertFalse(program.sale_ok)
        self.assertEqual(program.pos_config_ids, self.config)
        self.assertEqual(program.pos_excluded_preset_ids, self.types['online'])
        rule = program.rule_ids
        self.assertEqual((rule.reward_point_mode, rule.reward_point_amount), ('money', 0.01))
        reward = program.reward_ids
        self.assertEqual(len(reward), 1)
        self.assertEqual((reward.reward_type, reward.discount_mode, reward.discount, reward.required_points),
                         ('discount', 'per_order', 100.0, 100.0))
        self.assertEqual(reward.pos_min_order_amount, 699.0)
        self.assertTrue(reward.pos_once_per_order)
        # Loaded in the POS.
        self.assertIn('pos_whole_points', self.env['loyalty.program']._load_pos_data_fields(self.config))
        self.assertIn('pos_min_order_amount', self.env['loyalty.reward']._load_pos_data_fields(self.config))
        self.assertIn(program, self.config._get_program_ids())

        # Running it again keeps the manager's changes.
        rule.reward_point_amount = 0.02
        self.assertEqual(self.company._kitchen_points_setup(), program)
        self.assertEqual(rule.reward_point_amount, 0.02)
