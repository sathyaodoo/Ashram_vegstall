# -*- coding: utf-8 -*-
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


@tagged('post_install', '-at_install')
class TestStoresStockCount(TransactionCase):
    """Stock Count: count sheet, differences with reasons, approval, and the
    stock corrected by the difference."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.main_store = cls.env['stock.location']._get_main_store()
        cls.soap = cls.env['product.product'].create({'name': 'Soap', 'is_storable': True, 'standard_price': 30})
        cls.rice = cls.env['product.product'].create({'name': 'Rice 5 kg', 'is_storable': True, 'standard_price': 300})
        cls.oil = cls.env['product.product'].create({
            'name': 'Coconut Oil 1 L', 'is_storable': True, 'standard_price': 200, 'tracking': 'lot',
        })
        cls.lot_a = cls.env['stock.lot'].create({'name': 'OIL-A', 'product_id': cls.oil.id})
        cls.lot_b = cls.env['stock.lot'].create({'name': 'OIL-B', 'product_id': cls.oil.id})
        Quant = cls.env['stock.quant']
        Quant._update_available_quantity(cls.soap, cls.main_store, 10)
        Quant._update_available_quantity(cls.rice, cls.main_store, 4)
        Quant._update_available_quantity(cls.oil, cls.main_store, 5, lot_id=cls.lot_a)
        Quant._update_available_quantity(cls.oil, cls.main_store, 3, lot_id=cls.lot_b)
        cls.keeper = new_test_user(cls.env, login='cnt_keeper', groups='santhigiri_stores.group_stores_keeper')

    def _qty(self, product, lot=None):
        return product.with_context(location=self.main_store.id, lot_id=lot.id if lot else None).qty_available

    def _line(self, count, product, lot=None):
        return count.line_ids.filtered(lambda l: l.product_id == product and l.lot_id == (lot or l.lot_id.browse()))

    def test_count_and_approve(self):
        count = self.env['stores.stock.count'].with_user(self.keeper).create({'location_id': self.main_store.id})
        count = count.with_env(self.env)       # the keeper counts, the admin approves
        self.assertRegex(count.name, r'^CNT/\d\d-\d\d/\d{4}$')
        count.action_load()
        self.assertEqual(self._line(count, self.oil, self.lot_a).system_qty, 5)
        self.assertEqual(self._line(count, self.oil, self.lot_b).system_qty, 3)

        self._line(count, self.soap).counted_qty = 8                      # 2 short
        self._line(count, self.rice).counted_qty = 4                      # as expected
        self._line(count, self.oil, self.lot_a).counted_qty = 6           # 1 extra
        self._line(count, self.oil, self.lot_b).counted = True            # none left: 3 short
        with self.assertRaisesRegex(UserError, 'give the reason'):
            count.action_submit()
        self._line(count, self.soap).reason = 'theft'
        self._line(count, self.oil, self.lot_a).reason = 'found'
        self._line(count, self.oil, self.lot_b).reason = 'damage'
        count.with_user(self.keeper).action_submit()
        self.assertEqual(count.state, 'to_approve')
        self.assertEqual(count.variance_count, 3)
        self.assertEqual((count.shortage_value, count.excess_value, count.variance_value), (660, 200, -460))

        # Two soaps sold while the count waits: the count corrects by the
        # difference, so they are not lost a second time.
        self.env['stock.quant']._update_available_quantity(self.soap, self.main_store, -2)
        with self.assertRaisesRegex(UserError, 'Only a Stores Manager'):
            count.with_user(self.keeper).action_approve()
        count.action_approve()
        self.assertEqual(count.state, 'done')
        self.assertEqual(self._qty(self.soap), 6)
        self.assertEqual(self._qty(self.rice), 4)
        self.assertEqual(self._qty(self.oil, self.lot_a), 6)
        self.assertEqual(self._qty(self.oil, self.lot_b), 0)
        self.assertEqual(len(count.move_ids), 3)
        self.assertTrue(all(count.move_ids.mapped('is_inventory')))
        self.assertEqual(set(count.move_ids.mapped('reference')), {count.name})

        variance = self.env['stores.stock.count.line'].search(
            [('count_id', '=', count.id), ('state', '=', 'done'), ('difference_qty', '!=', 0)])
        self.assertEqual(sum(variance.mapped('difference_value')), -460)

    def test_cycle_count_and_checks(self):
        count = self.env['stores.stock.count'].create({
            'location_id': self.main_store.id, 'scope': 'items', 'product_ids': [(6, 0, self.rice.ids)],
        })
        count.action_load()
        self.assertEqual(count.line_ids.product_id, self.rice)
        with self.assertRaisesRegex(UserError, 'not counted yet'):
            count.action_submit()

        # An item found on the shelf that the sheet did not list.
        count.write({'line_ids': [fields.Command.create({
            'product_id': self.soap.id, 'location_id': self.main_store.id, 'counted_qty': 1, 'reason': 'found',
        })]})
        manual = self._line(count, self.soap)
        self.assertFalse(manual.from_system)
        count.line_ids.filtered(lambda l: l.product_id == self.rice).counted_qty = 4
        # Reloading keeps both the count and the hand-added line.
        count.action_load()
        self.assertEqual(self._line(count, self.rice).counted_qty, 4)
        self.assertTrue(manual.exists())

        count.action_submit()
        count.action_open_reject()
        count.action_reject(reason='Recount soap')
        self.assertEqual((count.state, count.reject_reason), ('rejected', 'Recount soap'))
        count.action_reset_draft()
        self.assertEqual(count.state, 'draft')
        count.action_submit()
        count.action_approve()
        self.assertEqual(self._qty(self.soap), 11)
        with self.assertRaises(UserError):
            count.unlink()
