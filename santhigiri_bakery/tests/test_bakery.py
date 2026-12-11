# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


@tagged('post_install', '-at_install')
class TestBakery(TransactionCase):
    """Bake from the Bakery's ingredients, batch with an expiry date, send
    to the Supermarket."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.company = cls.env.company
        cls.company._kitchen_setup()
        cls.shelf = cls.company._supermarket_setup()['stock']
        cls.bakery = cls.company._bakery_setup()
        kg = cls.env.ref('uom.product_uom_kgm')
        unit = cls.env.ref('uom.product_uom_unit')
        cls.maida = cls.env['product.product'].create({
            'name': 'Maida', 'is_storable': True, 'kitchen_item_type': 'raw', 'uom_id': kg.id, 'standard_price': 40,
        })
        cls.bread = cls.env['product.product'].create({
            'name': 'Bread Loaf 400 g', 'kitchen_item_type': 'bakery', 'uom_id': unit.id, 'list_price': 45,
            'tracking': 'lot', 'use_expiration_date': True, 'expiration_time': 3,
        })
        cls.recipe = cls.env['mrp.bom'].create({
            'product_tmpl_id': cls.bread.product_tmpl_id.id, 'product_qty': 10, 'product_uom_id': unit.id,
            'consumption': 'flexible', 'effective_date': fields.Date.today() - timedelta(days=1),
            'bom_line_ids': [fields.Command.create({'product_id': cls.maida.id, 'product_qty': 4, 'product_uom_id': kg.id})],
        })
        cls.baker = new_test_user(cls.env, login='baker', groups='santhigiri_bakery.group_bakery_user')
        cls.bakery_manager = new_test_user(cls.env, login='bakery_mgr', groups='santhigiri_bakery.group_bakery_manager')
        cls.recipe.with_user(cls.bakery_manager).action_recipe_approve()
        cls.env['stock.quant']._update_available_quantity(cls.maida, cls.bakery, 10)

    def _bake(self, batches=1):
        cooking = self.env['kitchen.cooking'].with_user(self.baker).create({
            'product_id': self.bread.id, 'department_id': self.bakery.id, 'batches': batches,
        })
        cooking.action_cook()
        return cooking

    def _qty(self, location, lot=None):
        return self.bread.with_context(location=location.id, lot_id=lot.id if lot else None).qty_available

    def test_baking_makes_a_dated_batch_in_the_bakery(self):
        self.assertTrue(self.recipe.is_kitchen_recipe)
        self.assertEqual(self.recipe.recipe_state, 'approved')
        cooking = self._bake()
        self.assertEqual(cooking.output_location_id, self.bakery)
        lot = cooking.lot_id
        self.assertEqual(lot.name, cooking.name)
        self.assertEqual(fields.Datetime.context_timestamp(lot, lot.expiration_date).date(),
                         fields.Date.today() + timedelta(days=3))
        self.assertEqual(self._qty(self.bakery, lot), 10)
        self.assertEqual(self.maida.with_context(location=self.bakery.id).qty_available, 6)
        self.assertAlmostEqual(cooking.unit_cost, 16.0)                # 4 kg x 40 / 10 loaves

    def test_send_to_supermarket_oldest_first(self):
        old = self._bake().lot_id
        new = self._bake().lot_id
        old.expiration_date = fields.Datetime.now() + timedelta(days=1)
        wizard = self.env['bakery.send.supermarket'].with_user(self.baker).create({})
        line = wizard.line_ids.filtered(lambda l: l.product_id == self.bread)
        self.assertEqual(line.available_qty, 20)
        line.quantity = 12
        picking = self.env['stock.picking'].browse(wizard.action_send()['res_id'])
        self.assertEqual(picking.state, 'done')
        self.assertEqual({l.lot_id: l.quantity for l in picking.move_line_ids}, {old: 10, new: 2})
        self.assertEqual(self._qty(self.shelf), 12)
        self.assertEqual(self._qty(self.bakery), 8)

    def test_expired_bread_is_not_sent(self):
        lot = self._bake().lot_id
        lot.write({'expiration_date': fields.Datetime.now() - timedelta(hours=1),
                   'removal_date': fields.Datetime.now() - timedelta(hours=1)})
        wizard = self.env['bakery.send.supermarket'].with_user(self.baker).create({})
        self.assertFalse(wizard.line_ids.filtered(lambda l: l.product_id == self.bread))
        wizard.write({'line_ids': [fields.Command.create({'product_id': self.bread.id, 'quantity': 5})]})
        with self.assertRaisesRegex(UserError, 'Not enough in the Bakery'):
            wizard.action_send()

    def test_rules(self):
        # Bakery items are baked, not requisitioned.
        with self.assertRaises(ValidationError):
            self.env['stores.requisition'].create({
                'department_id': self.bakery.id,
                'line_ids': [fields.Command.create({'product_id': self.bread.id, 'requested_qty': 1})],
            }).action_submit()
        # A baker cannot approve recipes; the Bakery Manager approves bakery ones only.
        version = self.env['mrp.bom'].browse(self.recipe.action_recipe_new_version()['res_id'])
        with self.assertRaises(UserError):
            version.with_user(self.baker).action_recipe_approve()
        sambar = self.env['product.product'].create({'name': 'Sambar', 'kitchen_item_type': 'semi', 'is_storable': True})
        kitchen_recipe = self.env['mrp.bom'].create({
            'product_tmpl_id': sambar.product_tmpl_id.id, 'product_qty': 1,
            'bom_line_ids': [fields.Command.create({'product_id': self.maida.id, 'product_qty': 1})],
        })
        with self.assertRaisesRegex(UserError, 'Kitchen Manager'):
            kitchen_recipe.with_user(self.bakery_manager).action_recipe_approve()
        # Bakers see the Bakery's baking only.
        kitchen = self.company._kitchen_find_department('KIT')
        self.env['stock.quant']._update_available_quantity(self.maida, kitchen, 5)
        self._bake()
        own = self.env['kitchen.cooking'].with_user(self.baker).search([])
        self.assertTrue(own)
        self.assertEqual(own.department_id, self.bakery)

    def test_barcode_and_batch_labels(self):
        self.assertTrue(self.bread.barcode and self.bread.barcode.startswith('20'))
        cooking = self._bake()
        html = self.env['ir.actions.report']._render_qweb_html(
            'santhigiri_bakery.action_report_bakery_labels', cooking.ids)[0].decode()
        self.assertEqual(html.count('Use by'), 10)                    # one label per loaf
        self.assertIn(self.bread.barcode, html)
        self.assertIn(cooking.lot_id.name, html)
