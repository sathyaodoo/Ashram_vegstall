# -*- coding: utf-8 -*-
from psycopg2 import IntegrityError

from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules

from .test_kitchen_pos import KitchenPosCommon


@tagged('post_install', '-at_install')
class TestKitchenDayClose(KitchenPosCommon):
    """End of the day: count the leftovers, carry forward, send to the
    Ashram or write off, and see what went missing."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.meals.standard_price = 30.0
        cls.waste = cls.company._kitchen_leftover_location('waste')
        cls.ashram = cls.company._kitchen_leftover_location('ashram')

    def _close(self):
        return self.env['kitchen.day.close'].create({})

    def _line(self, close, product):
        return close.line_ids.filtered(lambda l: l.product_id == product)

    def test_counting_sheet(self):
        # 10 plates at the start of the day, 3 sold.
        self.open_new_session()
        self._sell([(self.meals, 3)])
        close = self._close()
        meals = self._line(close, self.meals)
        self.assertEqual(meals.location_id, self.ready)
        self.assertEqual((meals.opening_qty, meals.in_qty, meals.out_qty, meals.expected_qty), (10, 0, 3, 7))
        # Proposed: all of it carried forward.
        self.assertEqual((meals.counted_qty, meals.wastage_qty, meals.ashram_qty, meals.carry_qty), (7, 0, 0, 7))
        # Semi-finished leftovers are on the sheet too, from the Kitchen.
        batter = self._line(close, self.batter)
        self.assertEqual((batter.location_id, batter.expected_qty), (self.kitchen, 1.0))
        # Made to Order dishes have no stock of their own.
        self.assertFalse(self._line(close, self.dosa))

    def test_close_moves_the_leftovers(self):
        close = self._close()
        meals = self._line(close, self.meals)
        # 10 expected, 9 found: 2 thrown away, 3 to the Ashram, 4 for tomorrow.
        meals.write({'counted_qty': 9, 'wastage_qty': 2, 'ashram_qty': 3})
        self.assertEqual((meals.carry_qty, meals.shortage_qty), (4, 1))
        close.action_close()
        self.assertEqual(close.state, 'done')
        self.assertEqual(self._qty(self.meals, self.ready), 4)
        self.assertEqual(self._qty(self.meals, self.waste), 2)
        self.assertEqual(self._qty(self.meals, self.ashram), 3)
        self.assertEqual(len(close.move_ids), 3)
        self.assertTrue(all(m.state == 'done' for m in close.move_ids))
        self.assertEqual((close.wastage_value, close.ashram_value, close.shortage_value), (60, 90, 30))
        # Tomorrow's sheet starts from what was carried forward.
        self.assertEqual(self.config.kitchen_pos_availability()[self.meals.product_tmpl_id.id], 4)

    def test_more_counted_than_expected(self):
        close = self._close()
        self._line(close, self.meals).counted_qty = 11
        close.action_close()
        self.assertEqual(self._qty(self.meals, self.ready), 11)
        self.assertEqual(self._line(close, self.meals).shortage_qty, -1)

    def test_leftover_goes_where_the_item_says(self):
        self.meals.kitchen_leftover_action = 'ashram'
        self.batter.kitchen_leftover_action = 'waste'
        close = self._close()
        meals, batter = self._line(close, self.meals), self._line(close, self.batter)
        self.assertEqual((meals.ashram_qty, meals.wastage_qty, meals.carry_qty), (10, 0, 0))
        self.assertEqual((batter.wastage_qty, batter.carry_qty), (1, 0))
        # A recount moves the whole leftover with it.
        meals.counted_qty = 8
        meals._onchange_counted_qty()
        self.assertEqual((meals.ashram_qty, meals.carry_qty), (8, 0))

    def test_unpaid_tables_block_the_close(self):
        self.open_new_session()
        self._sell([(self.meals, 2)], draft=True)
        close = self._close()
        with self.assertRaisesRegex(UserError, 'not paid'):
            close.action_close()
        self.assertEqual(close.state, 'draft')

    def test_cannot_send_out_more_than_counted(self):
        close = self._close()
        self._line(close, self.meals).write({'counted_qty': 5, 'wastage_qty': 4, 'ashram_qty': 2})
        with self.assertRaisesRegex(UserError, 'more than the 5'):
            close.action_close()
        self.assertEqual(self._qty(self.meals, self.ready), 10)

    def test_refresh_keeps_the_counts(self):
        close = self._close()
        self._line(close, self.meals).write({'counted_qty': 6, 'wastage_qty': 1})
        self.open_new_session()
        self._sell([(self.meals, 2)])
        close.action_refresh()
        meals = self._line(close, self.meals)
        self.assertEqual((meals.out_qty, meals.expected_qty), (2, 8))
        self.assertEqual((meals.counted_qty, meals.wastage_qty, meals.shortage_qty), (6, 1, 2))

    def test_only_the_manager_closes(self):
        cook = new_test_user(self.env, login='day_cook', groups='santhigiri_kitchen.group_kitchen_user',
                             company_id=self.company.id)
        close = self._close().with_user(cook)
        self._line(close, self.meals).counted_qty = 9   # the cook counts
        with self.assertRaisesRegex(UserError, 'Kitchen Manager'):
            close.action_close()

    def test_one_close_a_day(self):
        self._close()
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.env.cr.savepoint():
            self._close()

    def test_closed_day_cannot_be_deleted(self):
        close = self._close()
        close.action_close()
        with self.assertRaises(UserError):
            close.unlink()
