# -*- coding: utf-8 -*-
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


@tagged('post_install', '-at_install')
class TestStoresDamage(TransactionCase):
    """Damage Report: assessed, approved, then returned / sent to the
    kitchen / scrapped, with its cost."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.main_store = cls.env['stock.location']._get_main_store()
        cls.kitchen = cls.env.ref('santhigiri_stores.location_kitchen')
        cls.vendor = cls.env['res.partner'].create({'name': 'Oil Mills', 'supplier_rank': 1})
        cls.oil = cls.env['product.product'].create({
            'name': 'Coconut Oil 1 L', 'is_storable': True, 'purchase_ok': True, 'standard_price': 200,
            'tracking': 'lot', 'use_expiration_date': True, 'expiration_time': 180,
        })
        cls.soap = cls.env['product.product'].create({'name': 'Soap', 'is_storable': True, 'standard_price': 30})
        cls.rice = cls.env['product.product'].create({'name': 'Rice 5 kg', 'is_storable': True, 'standard_price': 300})
        cls.env['stock.quant']._update_available_quantity(cls.soap, cls.main_store, 10)
        cls.env['stock.quant']._update_available_quantity(cls.rice, cls.main_store, 4)
        # Oil received from the vendor: the batch remembers who supplied it.
        order = cls.env['purchase.order'].create({
            'partner_id': cls.vendor.id,
            'order_line': [fields.Command.create({'product_id': cls.oil.id, 'product_qty': 6, 'price_unit': 200})],
        })
        order.button_confirm()
        receipt = order._stores_create_grn()
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        cls.oil_lot = receipt.move_line_ids.lot_id
        cls.keeper = new_test_user(cls.env, login='dmg_keeper', groups='santhigiri_stores.group_stores_keeper')

    def _report(self, lines):
        return self.env['stores.damage'].create({
            'location_id': self.main_store.id,
            'line_ids': [fields.Command.create(vals) for vals in lines],
        })

    def _qty(self, product, location):
        return product.with_context(location=location.id).qty_available

    def test_three_routes(self):
        damage = self._report([
            {'product_id': self.soap.id, 'quantity': 2, 'reason': 'broken', 'disposition': 'scrap'},
            {'product_id': self.oil.id, 'lot_id': self.oil_lot.id, 'quantity': 3, 'reason': 'transit',
             'disposition': 'vendor'},
            {'product_id': self.rice.id, 'quantity': 1, 'reason': 'handling', 'disposition': 'production'},
        ])
        self.assertRegex(damage.name, r'^DMG/\d\d-\d\d/\d{4}$')
        oil_line = damage.line_ids.filtered(lambda l: l.product_id == self.oil)
        rice_line = damage.line_ids.filtered(lambda l: l.product_id == self.rice)
        self.assertEqual(oil_line.vendor_id, self.vendor)            # from the batch's receipt
        self.assertEqual(rice_line.production_location_id, self.kitchen)

        damage.with_user(self.keeper).action_submit()
        self.assertEqual(damage.state, 'to_approve')
        with self.assertRaisesRegex(UserError, 'Only a Stores Manager'):
            damage.with_user(self.keeper).action_approve()
        damage.action_approve()
        self.assertEqual(damage.state, 'done')

        self.assertEqual(self._qty(self.soap, self.main_store), 8)
        self.assertEqual(damage.scrap_ids.state, 'done')
        self.assertIn('Broken / Leaking', damage.scrap_ids.scrap_reason_tag_ids.mapped('name'))
        returned = damage.picking_ids.filtered(lambda p: p.partner_id == self.vendor)
        self.assertEqual((returned.state, returned.location_dest_id.usage), ('done', 'supplier'))
        self.assertEqual(returned.move_line_ids.lot_id, self.oil_lot)
        self.assertEqual(self._qty(self.oil, self.main_store), 3)
        self.assertEqual(self._qty(self.rice, self.kitchen), 1)
        self.assertEqual((damage.loss_value, damage.vendor_value, damage.production_value), (60, 600, 300))
        analysis = self.env['stores.damage.line'].search([('damage_id', '=', damage.id), ('state', '=', 'done')])
        self.assertEqual(len(analysis), 3)

    def test_assessment_checks(self):
        damage = self._report([{'product_id': self.soap.id, 'quantity': 2, 'reason': 'broken'}])
        with self.assertRaisesRegex(UserError, 'choose the route'):
            damage.action_submit()
        damage.line_ids.write({'disposition': 'scrap', 'quantity': 50})
        with self.assertRaisesRegex(UserError, 'only 10'):
            damage.action_submit()
        oil = self._report([{'product_id': self.oil.id, 'quantity': 1, 'reason': 'expired', 'disposition': 'scrap'}])
        with self.assertRaisesRegex(UserError, 'choose the batch'):
            oil.action_submit()

    def test_reject(self):
        damage = self._report([{'product_id': self.soap.id, 'quantity': 1, 'reason': 'broken', 'disposition': 'scrap'}])
        damage.action_submit()
        wizard = self.env['stores.damage.reject'].create({'damage_id': damage.id, 'reason': 'Still sellable'})
        wizard.action_reject()
        self.assertEqual((damage.state, damage.reject_reason), ('rejected', 'Still sellable'))
        self.assertEqual(self._qty(self.soap, self.main_store), 10)
        damage.action_reset_draft()
        self.assertEqual(damage.state, 'draft')
