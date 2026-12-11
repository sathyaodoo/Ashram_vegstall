# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from odoo.addons.pos_restaurant.tests.test_frontend import TestFrontendCommon


@tagged('post_install', '-at_install')
class TestKitchenPosTour(TestFrontendCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref('santhigiri_kitchen.group_kitchen_manager')
        company = cls.env.company
        warehouse = cls.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
        if not company._kitchen_find_department('KIT'):
            cls.env['stock.location'].create({
                'name': 'Kitchen', 'usage': 'internal', 'company_id': company.id,
                'location_id': warehouse.view_location_id.id, 'dept_code': 'KIT',
            })
        setup = company._kitchen_setup()
        # Like the live POS: no kitchen printer. The test printer at
        # 127.0.0.1 fails, and a failed print leaves the order unsent in the POS.
        cls.main_pos_config.write({
            'is_kitchen_pos': True, 'picking_type_id': setup['restaurant_type'].id,
            'is_order_printer': False, 'printer_ids': [(5, 0, 0)],
        })

        unit = cls.env.ref('uom.product_uom_unit')
        menu = cls.env['pos.category'].create({'name': 'Kitchen Menu'})
        kg = cls.env.ref('uom.product_uom_kgm')
        batter = cls.env['product.product'].create({
            'name': 'Kitchen Batter', 'type': 'consu', 'kitchen_item_type': 'semi', 'uom_id': kg.id,
        })
        meals = cls.env['product.product'].create({
            'name': 'Kitchen Meals', 'type': 'consu', 'kitchen_item_type': 'dish',
            'dish_preparation': 'batch', 'available_in_pos': True, 'pos_categ_ids': [(6, 0, menu.ids)], 'list_price': 80.0, 'uom_id': cls.env.ref('santhigiri_kitchen.uom_plate').id,
        })
        dosa = cls.env['product.product'].create({
            'name': 'Kitchen Dosa', 'type': 'consu', 'kitchen_item_type': 'dish',
            'dish_preparation': 'to_order', 'available_in_pos': True, 'pos_categ_ids': [(6, 0, menu.ids)], 'list_price': 50.0, 'uom_id': unit.id,
        })
        recipe = cls.env['mrp.bom'].create({
            'product_tmpl_id': dosa.product_tmpl_id.id, 'product_qty': 1.0, 'product_uom_id': unit.id,
            'effective_date': fields.Date.today() - timedelta(days=1),
            'bom_line_ids': [fields.Command.create({'product_id': batter.id, 'product_qty': 0.15, 'product_uom_id': kg.id})],
        })
        recipe.action_recipe_approve()
        cls.env['stock.quant']._update_available_quantity(meals, setup['ready'], 2.0)
        cls.batter = batter
        cls.kitchen = company._kitchen_find_department('KIT')

    def test_order_types_on_pos(self):
        """Takeaway with parcel charges paid in cash; an order changed to
        Swiggy: platform number, no parcel charges, only the Swiggy method."""
        company = self.env.company
        self.env['stock.quant']._update_available_quantity(self.batter, self.kitchen, 1.0)
        meals = self.env['product.product'].search([('name', '=', 'Kitchen Meals')])
        self.env['stock.quant']._update_available_quantity(meals, company._kitchen_ready_location(), 5.0)
        meals.parcel_charge = 10.0
        types = company._kitchen_order_types_setup()
        types['dine_in'].name = 'Dine In'
        types['parcel'].taxes_id = False
        swiggy = types['online'].filtered(lambda p: p.name == 'Swiggy')

        self.start_pos_tour('santhigiri_kitchen_order_types')

        orders = self.env['pos.order'].search([('config_id', '=', self.main_pos_config.id)], order='id')
        self.assertEqual(len(orders), 2)
        takeaway, online = orders
        self.assertEqual(takeaway.state, 'paid')
        self.assertEqual(takeaway.preset_id, types['takeaway'])
        self.assertEqual(takeaway.floating_order_name, 'Ravi')
        parcel = takeaway.lines.filtered(lambda l: l.product_id == types['parcel'])
        self.assertEqual((parcel.qty, parcel.price_unit), (1.0, 20.0))
        self.assertEqual(takeaway.payment_ids.payment_method_id.name, 'Cash')

        self.assertEqual(online.state, 'paid')
        self.assertEqual(online.preset_id, swiggy)
        self.assertEqual(online.online_order_ref, 'SW778')
        self.assertEqual(online.partner_id, swiggy.kitchen_partner_id)
        self.assertFalse(online.lines.filtered(lambda l: l.product_id == types['parcel']))
        self.assertEqual(online.payment_ids.payment_method_id, swiggy.kitchen_payment_method_ids)

        # Paid without pressing Order: both still reached the kitchen.
        tickets = self.env['kitchen.ticket'].search([('order_id', 'in', orders.ids)])
        self.assertEqual(set(tickets.mapped('name')), {'Ravi', 'Swiggy SW778'})
        self.assertFalse(tickets.line_ids.filtered(lambda l: l.product_id == types['parcel']))

        # Order Status screen at the pickup counter.
        swiggy_tickets = tickets.filtered(lambda t: t.order_id == online)
        swiggy_tickets.action_kitchen_next()
        swiggy_tickets.action_kitchen_next()
        self.pos_admin.group_ids |= self.env.ref('santhigiri_kitchen.group_kitchen_user')
        self.start_tour('/odoo/action-santhigiri_kitchen.action_kitchen_order_status',
                        'santhigiri_kitchen_order_status', login='pos_admin')
        self.assertTrue(online.kitchen_picked_up)
        self.assertFalse(takeaway.kitchen_picked_up)

    def test_points_on_pos(self):
        """Customer by phone, 100 points = Rs 100 off a bill of Rs 699 or
        more (once), whole points earned; a new customer registered."""
        company = self.env.company
        meals = self.env['product.product'].search([('name', '=', 'Kitchen Meals')])
        meals.taxes_id = False
        self.env['stock.quant']._update_available_quantity(meals, company._kitchen_ready_location(), 20.0)
        types = company._kitchen_order_types_setup()
        types['dine_in'].name = 'Dine In'
        types['parcel'].taxes_id = False
        program = company._kitchen_points_setup()
        meera = self.env['res.partner'].create({'name': 'Meera', 'phone': '+91 98470 12345'})
        card = self.env['loyalty.card'].create({'program_id': program.id, 'partner_id': meera.id, 'points': 150})

        self.start_pos_tour('santhigiri_kitchen_points')

        orders = self.env['pos.order'].search([('config_id', '=', self.main_pos_config.id)], order='id')
        self.assertEqual(len(orders), 3)
        table, takeaway, swiggy = orders
        self.assertEqual(table.partner_id, meera)
        self.assertAlmostEqual(table.amount_total, 620.0)
        # 150 - 100 used + 7 earned on Rs 720 (whole points).
        self.assertAlmostEqual(card.points, 57.0)

        anu = self.env['res.partner'].search([('phone', '=', '9000000001')])
        self.assertEqual(anu.name, 'Anu')
        self.assertEqual(takeaway.partner_id, anu)
        self.assertEqual(takeaway.floating_order_name, 'Anu')
        anu_card = self.env['loyalty.card'].search([('partner_id', '=', anu.id), ('program_id', '=', program.id)])
        # Rs 160 meals + Rs 20 parcel: 1 point.
        self.assertAlmostEqual(anu_card.points, 1.0)

        # Swiggy orders earn nothing for the platform.
        self.assertEqual(swiggy.preset_id.name, 'Swiggy')
        self.assertFalse(self.env['loyalty.card'].search([
            ('partner_id', '=', swiggy.partner_id.id), ('program_id', '=', program.id), ('points', '>', 0)]))

    def test_sold_out_on_pos(self):
        self.start_pos_tour('santhigiri_kitchen_sold_out')

    def test_send_to_kitchen_display(self):
        self.env['stock.quant']._update_available_quantity(self.batter, self.kitchen, 1.0)
        self.start_pos_tour('santhigiri_kitchen_send')
        ticket = self.env['kitchen.ticket'].search([('config_id', '=', self.main_pos_config.id)])
        self.assertEqual(len(ticket), 1)
        self.assertEqual(ticket.station, 'kitchen')
        self.assertEqual(ticket.name, 'Table 5')
        self.assertEqual(ticket.floor_id, ticket.table_id.floor_id)
        self.assertEqual(sorted(ticket.line_ids.mapped(lambda l: (l.product_id.name, l.qty, l.is_serve))),
                         [('Kitchen Dosa', 2.0, False), ('Kitchen Meals', 1.0, True)])

        self.pos_admin.group_ids |= self.env.ref('santhigiri_kitchen.group_kitchen_user')
        self.start_tour('/odoo/action-santhigiri_kitchen.action_kitchen_display_kitchen',
                        'santhigiri_kitchen_display', login='pos_admin')
        self.assertEqual(ticket.state, 'ready')

    def test_cancel_sent_dishes_asks_a_reason(self):
        self.env['stock.quant']._update_available_quantity(self.batter, self.kitchen, 1.0)
        self.start_pos_tour('santhigiri_kitchen_void')
        logs = self.env['pos.control.log'].search([('config_id', '=', self.main_pos_config.id)], order='id')
        self.assertEqual(logs.mapped(lambda l: (l.control_type, l.product_id.name, l.qty, l.reason_id.name, l.note)), [
            ('void', 'Kitchen Dosa', 1.0, 'Customer changed / cancelled the order', False),
            ('void', 'Kitchen Dosa', 1.0, 'Other', 'Whole order cancelled: guest left'),
        ])
        ticket = self.env['kitchen.ticket'].search([('config_id', '=', self.main_pos_config.id)])
        self.assertEqual(ticket.line_ids.mapped(lambda l: (l.qty, l.cancelled_qty)), [(2.0, 2.0)],
                         'both cancellations reached the kitchen')

    def test_split_bill_does_not_resend(self):
        self.env['stock.quant']._update_available_quantity(self.batter, self.kitchen, 1.0)
        self.start_pos_tour('santhigiri_kitchen_split')
        tickets = self.env['kitchen.ticket'].search([('config_id', '=', self.main_pos_config.id)], order='id')
        orders = self.env['pos.order'].search([('config_id', '=', self.main_pos_config.id)], order='id')
        self.assertEqual(len(orders), 2)
        table, split = orders

        def sent(lines):
            totals = {}
            for line in lines:
                totals[line.product_id.name] = totals.get(line.product_id.name, 0) + line.qty - line.cancelled_qty
            return totals

        # The first ticket is untouched for the cook: 3 dosa and the meals,
        # nothing struck through; the extra dosa is a ticket of its own.
        self.assertEqual(len(tickets), 2)
        first, extra = tickets
        self.assertEqual(sent(first.line_ids), {'Kitchen Dosa': 3, 'Kitchen Meals': 1})
        self.assertEqual(sent(extra.line_ids), {'Kitchen Dosa': 1})
        self.assertEqual(extra.order_id, split)
        # What each bill has counts as sent for that bill.
        TicketLine = self.env['kitchen.ticket.line']
        self.assertEqual(sent(TicketLine.search([('order_id', '=', table.id)])), {'Kitchen Dosa': 2})
        self.assertEqual(sent(TicketLine.search([('order_id', '=', split.id)])),
                         {'Kitchen Dosa': 2, 'Kitchen Meals': 1})
        # Sending either bill again sends nothing.
        table.kitchen_send()
        split.kitchen_send()
        self.assertEqual(self.env['kitchen.ticket'].search_count([('config_id', '=', self.main_pos_config.id)]), 2)

    def test_qr_order_reaches_the_kitchen(self):
        config = self.main_pos_config
        config.write({
            'self_ordering_mode': 'mobile',
            'self_ordering_service_mode': 'table',
            'self_ordering_pay_after': 'meal',
            'use_presets': False,
        })
        config.with_user(self.pos_user).open_ui()
        config.current_session_id.set_opening_control(0, '')
        table = config.floor_ids.table_ids.filtered(lambda t: t.table_number == 2)[:1]
        self.start_tour(config._get_self_order_route(table.id), 'santhigiri_kitchen_qr_order')

        order = self.env['pos.order'].search([('config_id', '=', config.id), ('source', '=', 'mobile')])
        self.assertEqual(order.state, 'draft')          # paid at the table, after the meal
        ticket = self.env['kitchen.ticket'].search([('order_id', '=', order.id)])
        self.assertEqual(ticket.name, 'Table 2')
        self.assertEqual(ticket.waiter, 'QR order')
        self.assertEqual(ticket.line_ids.mapped(lambda l: (l.product_id.name, l.qty)), [('Kitchen Meals', 1.0)])

    def test_table_qr_codes_are_printed_here(self):
        config = self.main_pos_config
        config.self_ordering_mode = 'mobile'
        rows = config._kitchen_table_qr_rows()
        self.assertEqual(len(rows), len(config.floor_ids.table_ids))
        self.assertTrue(all(row['qr_src'].startswith('/report/barcode/?barcode_type=QR') for row in rows))
        html, _ = self.env['ir.actions.report']._render_qweb_html(
            'santhigiri_kitchen.action_report_table_qr', config.ids)
        self.assertIn('Table %s' % rows[0]['table'], html.decode())
        self.assertNotIn('odoo.com', html.decode())
