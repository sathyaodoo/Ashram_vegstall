# -*- coding: utf-8 -*-
import json
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


class KitchenPosCommon(TestPoSCommon):
    """A restaurant POS linked to the kitchen, with a batch dish, a Made to
    Order dish and a juice."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.env.user.group_ids |= cls.env.ref('santhigiri_kitchen.group_kitchen_manager')
        company = cls.company
        warehouse = cls.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
        Location = cls.env['stock.location']
        cls.kitchen = Location.create({
            'name': 'Kitchen', 'usage': 'internal', 'company_id': company.id,
            'location_id': warehouse.view_location_id.id, 'dept_code': 'KIT',
        })
        cls.juice = Location.create({
            'name': 'Juice', 'usage': 'internal', 'company_id': company.id,
            'location_id': warehouse.view_location_id.id, 'dept_code': 'JUI',
        })
        cls.config = cls.basic_config
        cls.config.module_pos_restaurant = True
        setup = company._kitchen_setup()
        cls.ready = setup['ready']
        cls.restaurant_type = setup['restaurant_type']

        kg = cls.env.ref('uom.product_uom_kgm')
        unit = cls.env.ref('uom.product_uom_unit')

        def item(name, kind, uom, **extra):
            return cls.env['product.product'].create(dict({
                'name': name, 'type': 'consu', 'kitchen_item_type': kind,
                'uom_id': uom.id, 'company_id': company.id,
            }, **extra))

        cls.batter = item('Dosa Batter', 'semi', kg)
        cls.orange = item('Orange', 'raw', kg)
        cls.meals = item('Sambar Rice', 'dish', unit, dish_preparation='batch',
                         available_in_pos=True, list_price=80.0)
        cls.dosa = item('Plain Dosa', 'dish', unit, dish_preparation='to_order',
                        available_in_pos=True, list_price=50.0)
        cls.juice_dish = item('Orange Juice', 'dish', unit, dish_preparation='to_order',
                              kitchen_station='juice', available_in_pos=True, list_price=60.0)
        cls.dosa_recipe = cls._recipe(cls.dosa, [(cls.batter, 0.15, kg)])
        cls._recipe(cls.juice_dish, [(cls.orange, 0.4, kg)])

        Quant = cls.env['stock.quant']
        Quant._update_available_quantity(cls.meals, cls.ready, 10.0)
        Quant._update_available_quantity(cls.batter, cls.kitchen, 1.0)
        Quant._update_available_quantity(cls.orange, cls.juice, 2.0)

    @classmethod
    def _recipe(cls, product, lines, version_date=None):
        recipe = cls.env['mrp.bom'].create({
            'product_tmpl_id': product.product_tmpl_id.id,
            'product_qty': 1.0,
            'product_uom_id': product.uom_id.id,
            'company_id': cls.company.id,
            'effective_date': version_date or fields.Date.today() - timedelta(days=30),
            'bom_line_ids': [
                fields.Command.create({'product_id': p.id, 'product_qty': q, 'product_uom_id': u.id})
                for p, q, u in lines
            ],
        })
        recipe.action_recipe_approve()
        return recipe

    def _qty(self, product, location):
        return product.with_context(location=location.id).qty_available

    def _sell(self, lines, draft=False):
        args = {'pos_order_lines_ui_args': lines}
        if draft:
            args.update(pos_order_ui_args={'state': 'draft'}, payments=[])
        return self._create_orders([args])


@tagged('post_install', '-at_install')
class TestKitchenPos(KitchenPosCommon):
    """Restaurant POS sells batch dishes from Ready Food and Made to Order
    dishes from their station's ingredients."""

    def test_setup_links_restaurant_pos(self):
        self.assertTrue(self.config.is_kitchen_pos)
        self.assertEqual(self.config.picking_type_id, self.restaurant_type)
        self.assertEqual(self.restaurant_type.default_location_src_id, self.ready)
        self.assertEqual(self.dosa_recipe.type, 'phantom')

    def test_sale_takes_stock_from_the_right_place(self):
        self.open_new_session()
        order = list(self._sell([(self.meals, 3), (self.dosa, 2), (self.juice_dish, 1)]).values())[0]
        self.assertEqual(order.state, 'paid')
        self.assertTrue(order.picking_ids)
        self.assertEqual(set(order.picking_ids.mapped('state')), {'done'})
        # Batch dish from Ready Food, dosa's batter from the Kitchen,
        # juice's oranges from the Juice Counter.
        self.assertAlmostEqual(self._qty(self.meals, self.ready), 7.0)
        self.assertAlmostEqual(self._qty(self.batter, self.kitchen), 0.7)
        self.assertAlmostEqual(self._qty(self.orange, self.juice), 1.6)

    def test_availability_counts_stock_and_open_tables(self):
        self.open_new_session()
        left = self.config.kitchen_pos_availability()
        self.assertEqual(left[self.meals.product_tmpl_id.id], 10.0)
        self.assertEqual(left[self.dosa.product_tmpl_id.id], 6)      # 1 kg / 0.15 kg
        self.assertEqual(left[self.juice_dish.product_tmpl_id.id], 5)  # 2 kg / 0.4 kg

        # A table orders 4 meals and 2 dosas but has not paid yet.
        self._sell([(self.meals, 4), (self.dosa, 2)], draft=True)
        left = self.config.kitchen_pos_availability()
        self.assertEqual(left[self.meals.product_tmpl_id.id], 6.0)
        self.assertEqual(left[self.dosa.product_tmpl_id.id], 4)
        # Stock itself is untouched until payment.
        self.assertAlmostEqual(self._qty(self.meals, self.ready), 10.0)

    def test_sold_out_at_zero(self):
        self.open_new_session()
        self._sell([(self.juice_dish, 5)])
        self.assertEqual(self.config.kitchen_pos_availability()[self.juice_dish.product_tmpl_id.id], 0)

    def test_sale_uses_recipe_version_in_force(self):
        # A draft version 2 needing double batter must not be used.
        new = self.env['mrp.bom'].browse(self.dosa_recipe.action_recipe_new_version()['res_id'])
        new.bom_line_ids.with_context(kitchen_recipe_unlock=True).product_qty = 0.3
        self.open_new_session()
        self._sell([(self.dosa, 2)])
        self.assertAlmostEqual(self._qty(self.batter, self.kitchen), 0.7)

        # Approved and in force, it is.
        new.action_recipe_approve()
        self._sell([(self.dosa, 1)])
        self.assertAlmostEqual(self._qty(self.batter, self.kitchen), 0.4)

    def test_expired_ingredients_are_not_counted(self):
        kg = self.env.ref('uom.product_uom_kgm')
        lime = self.env['product.product'].create({
            'name': 'Lime', 'type': 'consu', 'is_storable': True, 'kitchen_item_type': 'raw',
            'uom_id': kg.id, 'company_id': self.company.id,
            'tracking': 'lot', 'use_expiration_date': True, 'expiration_time': 10,
        })
        now = fields.Datetime.now()
        for name, days, qty in (('LIME-OLD', -1, 1.0), ('LIME-NEW', 5, 0.4)):
            lot = self.env['stock.lot'].create({
                'name': name, 'product_id': lime.id, 'company_id': self.company.id,
                'expiration_date': now + timedelta(days=days),
            })
            self.env['stock.quant']._update_available_quantity(lime, self.juice, qty, lot_id=lot)
        soda = self.env['product.product'].create({
            'name': 'Lime Soda', 'type': 'consu', 'kitchen_item_type': 'dish', 'dish_preparation': 'to_order',
            'kitchen_station': 'juice', 'available_in_pos': True, 'list_price': 40.0,
            'uom_id': self.env.ref('uom.product_uom_unit').id, 'company_id': self.company.id,
        })
        self._recipe(soda, [(lime, 0.2, kg)])
        # 0.4 kg good lime makes 2; the expired kilo does not count.
        self.assertEqual(self.config.kitchen_pos_availability()[soda.product_tmpl_id.id], 2)

    def test_non_kitchen_pos_is_not_counted(self):
        self.config.is_kitchen_pos = False
        self.assertEqual(self.config.kitchen_pos_availability(), {})


@tagged('post_install', '-at_install')
class TestKitchenTickets(KitchenPosCommon):
    """The waiter's Send button and QR orders put tickets on the station
    displays, each dish once."""

    def _table_order(self, lines):
        self.open_new_session()
        order = list(self._sell(lines, draft=True).values())[0]
        return order, {line.product_id: line for line in order.lines}

    def _tickets(self, order):
        return self.env['kitchen.ticket'].search([('order_id', '=', order.id)])

    @contextmanager
    def _bus(self):
        """Bus notifications sent inside the block, as (type, payload)."""
        sent = []
        Bus = type(self.env['bus.bus'])
        with patch.object(Bus, '_sendone', autospec=True,
                          side_effect=lambda bus, channel, kind, payload: sent.append((kind, payload))):
            yield sent

    def test_send_routes_by_station(self):
        order, line = self._table_order([(self.meals, 2), (self.dosa, 3), (self.juice_dish, 1)])
        line[self.dosa].note = '[{"text": "less oil", "colorIndex": 0}]'
        with self._bus() as sent:
            order.kitchen_send({'internal_note': '[{"text": "Birthday", "colorIndex": 0}]'})
        tickets = self._tickets(order)
        kitchen = tickets.filtered(lambda t: t.station == 'kitchen')
        juice = tickets.filtered(lambda t: t.station == 'juice')
        self.assertEqual(len(kitchen), 1)
        self.assertEqual(len(juice), 1)
        self.assertEqual(kitchen.state, 'new')
        self.assertEqual(kitchen.note, 'Birthday')
        serve = kitchen.line_ids.filtered('is_serve')
        self.assertEqual(serve.product_id, self.meals)    # batch: plate and serve
        cook = kitchen.line_ids - serve
        self.assertEqual((cook.product_id, cook.qty, cook.note), (self.dosa, 3, 'less oil'))
        self.assertEqual(juice.line_ids.product_id, self.juice_dish)
        self.assertIn(('KITCHEN_TICKETS', {'company_id': self.company.id, 'stations': ['juice', 'kitchen']}),
                      [(kind, dict(payload, stations=sorted(payload['stations']))) for kind, payload in sent])

        # The displays read them, per station.
        data = self.env['kitchen.ticket'].with_company(self.company).kitchen_display_data('juice')
        self.assertEqual([t['id'] for t in data], juice.ids)

        # Sending again with nothing new sends nothing.
        order.kitchen_send()
        self.assertEqual(len(self._tickets(order)), 2)

        # One more dosa for the same table: a new ticket with just that one.
        line[self.dosa].qty = 4
        order.kitchen_send()
        extra = self._tickets(order) - tickets
        self.assertEqual((extra.station, extra.line_ids.product_id, extra.line_ids.qty), ('kitchen', self.dosa, 1))

    def test_ticket_shows_the_waiter(self):
        # Logged in on the POS with their PIN (pos_hr).
        waiter = self.env['hr.employee'].sudo().create({'name': 'Waiter 1', 'company_id': self.company.id})
        order, _line = self._table_order([(self.dosa, 1)])
        order.employee_id = waiter
        order.kitchen_send()
        self.assertEqual(self._tickets(order).waiter, 'Waiter 1')
        self.assertEqual(self._tickets(order)._kitchen_display_values()['waiter'], 'Waiter 1')

    def _sent(self, order):
        totals = {}
        for line in self.env['kitchen.ticket.line'].search([('order_id', '=', order.id)]):
            totals[line.product_id] = totals.get(line.product_id, 0) + line.qty - line.cancelled_qty
        return totals

    def test_split_bill_keeps_dishes_sent(self):
        order, line = self._table_order([(self.meals, 2), (self.dosa, 3)])
        order.kitchen_send()
        ticket = self._tickets(order)
        # Split: 1 dosa and both meals to a second bill.
        split = list(self._sell([(self.dosa, 1), (self.meals, 2)], draft=True).values())[0]
        new = {l.product_id: l for l in split.lines}
        line[self.dosa].qty = 2
        moved_meals = line[self.meals].uuid
        line[self.meals].unlink()
        pending = order.kitchen_lines_moved([
            {'from': line[self.dosa].uuid, 'to': new[self.dosa].uuid, 'qty': 1},
            {'from': moved_meals, 'to': new[self.meals].uuid, 'qty': 2},
            {'from': line[self.dosa].uuid, 'to': 'not-saved-yet', 'qty': 1},
        ])
        self.assertEqual([m['to'] for m in pending], ['not-saved-yet'])
        self.assertEqual(self._sent(order), {self.dosa: 2})
        self.assertEqual(self._sent(split), {self.dosa: 1, self.meals: 2})

        # Neither bill sends or cancels anything; the cook's ticket is unchanged.
        order.kitchen_send()
        split.kitchen_send()
        self.assertEqual(self._tickets(order), ticket)
        self.assertFalse(self._tickets(split))
        rows = {row['product']: row for row in ticket._kitchen_display_lines()}
        self.assertEqual((rows['Plain Dosa']['qty'], rows['Plain Dosa']['cancelled_qty']), (3, 0))

        # The split bill drops its dosa: struck through on the table's ticket.
        new[self.dosa].qty = 0
        split.kitchen_send()
        rows = {row['product']: row for row in ticket._kitchen_display_lines()}
        self.assertEqual((rows['Plain Dosa']['qty'], rows['Plain Dosa']['cancelled_qty']), (3, 1))
        self.assertEqual(self._sent(order), {self.dosa: 2})

    def test_merged_tables_keep_dishes_sent(self):
        first, line = self._table_order([(self.dosa, 2)])
        first.kitchen_send()
        second = list(self._sell([(self.dosa, 1)], draft=True).values())[0]
        second.kitchen_send()
        # Table 1 joins table 2: its dosa line merges into table 2's.
        dest = second.lines
        dest.qty = 3
        first.kitchen_lines_moved([{'from': line[self.dosa].uuid, 'to': dest.uuid, 'qty': 2}])
        first.action_pos_order_cancel()
        second.kitchen_send()
        self.assertEqual(self._sent(second), {self.dosa: 3})
        self.assertEqual(len(self._tickets(first) | self._tickets(second)), 2)
        self.assertFalse(self.env['kitchen.ticket.line'].search([('cancelled_qty', '>', 0)]))

    def test_display_merges_same_dish(self):
        order, line = self._table_order([(self.meals, 1)])
        order.kitchen_send()
        line[self.meals].copy({'order_id': order.id, 'qty': 2})
        order.kitchen_send()
        rows = self._tickets(order)[-1]._kitchen_display_lines()
        self.assertEqual([(r['product'], r['qty']) for r in rows], [('Sambar Rice', 2.0)])

    def test_non_dishes_are_not_sent(self):
        order, line = self._table_order([(self.batter, 1)])
        order.kitchen_send()
        self.assertFalse(self._tickets(order))

    def test_cancel_before_cooking(self):
        order, line = self._table_order([(self.dosa, 3), (self.juice_dish, 1)])
        order.kitchen_send()
        line[self.dosa].qty = 2
        order.kitchen_send()
        kitchen = self._tickets(order).filtered(lambda t: t.station == 'kitchen')
        self.assertEqual(kitchen.line_ids.cancelled_qty, 1)
        self.assertEqual(kitchen.state, 'new')

        # Whole line taken off: the juice ticket leaves the display.
        line[self.juice_dish].unlink()
        order.kitchen_send()
        self.assertEqual(self._tickets(order).filtered(lambda t: t.station == 'juice').state, 'cancel')

        # Already Ready: it went out, nothing to strike through.
        kitchen.action_kitchen_next()
        kitchen.action_kitchen_next()
        order.kitchen_send({'cancel_all': True})
        self.assertEqual(kitchen.line_ids.cancelled_qty, 1)

    def test_note_change_updates_open_ticket(self):
        order, line = self._table_order([(self.dosa, 1)])
        order.kitchen_send()
        line[self.dosa].customer_note = 'no onion'
        order.kitchen_send()
        ticket = self._tickets(order)
        self.assertEqual(len(ticket), 1)
        self.assertEqual(ticket.line_ids.note, 'no onion')

    def test_ready_tells_the_waiter(self):
        order, line = self._table_order([(self.dosa, 2)])
        order.kitchen_send()
        ticket = self._tickets(order)
        with self._bus() as sent:
            ticket.action_kitchen_next()
        self.assertEqual(ticket.state, 'preparing')
        self.assertTrue(ticket.date_preparing)
        self.assertFalse([p for kind, p in sent if kind.endswith('KITCHEN_READY')])

        with self._bus() as sent:
            ticket.action_kitchen_next()
        self.assertEqual(ticket.state, 'ready')
        ready = [p for kind, p in sent if kind.endswith('KITCHEN_READY')]
        self.assertEqual(len(ready), 1)
        self.assertEqual(ready[0]['items'], '2 × Plain Dosa')
        self.assertEqual(ready[0]['station'], 'Kitchen')
        self.assertEqual(ready[0]['name'], ticket.name)

        # Recall puts it back on the board.
        ticket.action_kitchen_recall()
        self.assertEqual(ticket.state, 'preparing')
        self.assertFalse(ticket.date_ready)

    def test_non_kitchen_pos_sends_nothing(self):
        order, line = self._table_order([(self.dosa, 1)])
        self.config.is_kitchen_pos = False
        self.assertFalse(order.kitchen_send())
        self.assertFalse(self._tickets(order))

    # ------------------------------------------------------------------
    # QR orders
    # ------------------------------------------------------------------

    def test_qr_order_goes_straight_to_the_stations(self):
        order, line = self._table_order([(self.dosa, 2), (self.juice_dish, 1)])
        with self._bus() as sent:
            order._kitchen_after_self_order({})
        tickets = self._tickets(order)
        self.assertEqual(sorted(tickets.mapped('station')), ['juice', 'kitchen'])
        self.assertEqual(set(tickets.mapped('waiter')), {'QR order'})
        alert = [p for kind, p in sent if kind.endswith('KITCHEN_SELF_ORDER')]
        self.assertEqual(len(alert), 1)
        self.assertIn('2 × Plain Dosa', alert[0]['items'])

        # Recorded as sent: the waiter's POS has nothing left to send...
        change = json.loads(order.last_order_preparation_change)
        self.assertEqual({k: v['quantity'] for k, v in change['lines'].items()},
                         {line[self.dosa].uuid: 2.0, line[self.juice_dish].uuid: 1.0})
        # ... and the waiter pressing Send anyway sends nothing twice.
        order.kitchen_send()
        self.assertEqual(self._tickets(order), tickets)

        # The customer orders one more dosa from the phone.
        line[self.dosa].qty = 3
        order._kitchen_after_self_order({self.dosa.id: 2.0, self.juice_dish.id: 1.0})
        extra = self._tickets(order) - tickets
        self.assertEqual((extra.line_ids.product_id, extra.line_ids.qty), (self.dosa, 1))

    def test_qr_order_refuses_sold_out(self):
        # 2 kg of oranges make 5 juices.
        order, line = self._table_order([(self.juice_dish, 6)])
        with self.assertRaisesRegex(UserError, 'not enough left of: Orange Juice'):
            order._kitchen_after_self_order({})
        self.assertFalse(self._tickets(order))

        # What the table already had is not checked again.
        line[self.juice_dish].qty = 5
        order._kitchen_after_self_order({})
        self.assertEqual(self._tickets(order).line_ids.qty, 5)
