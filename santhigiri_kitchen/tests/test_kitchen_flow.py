# -*- coding: utf-8 -*-
from ast import literal_eval
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


@tagged('post_install', '-at_install')
class TestKitchenFlow(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.company = cls.env.company
        setup = cls.company._kitchen_setup()
        cls.kitchen = setup['kitchen']
        cls.ready = setup['ready']
        cls.kg = cls.env.ref('uom.product_uom_kgm')
        cls.litre = cls.env.ref('uom.product_uom_litre')
        cls.plate = cls.env.ref('santhigiri_kitchen.uom_plate')

        def item(name, kind, uom, cost=0.0, **extra):
            return cls.env['product.product'].create(dict({
                'name': name, 'type': 'consu', 'is_storable': True,
                'kitchen_item_type': kind, 'uom_id': uom.id,
                'standard_price': cost,
            }, **extra))

        cls.rice = item('Raw Rice', 'raw', cls.kg, 60.0)
        cls.dal = item('Toor Dal', 'raw', cls.kg, 140.0)
        cls.sambar = item('Sambar', 'semi', cls.litre)
        cls.meals = item('Sambar Rice', 'dish', cls.plate, dish_preparation='batch', list_price=80.0)

        # 1 kg dal -> 10 L sambar; 4 kg rice + 6 L sambar -> 40 plates.
        cls.sambar_recipe = cls._recipe(cls.sambar, 10.0, cls.litre, [(cls.dal, 1.0, cls.kg)])
        cls.meals_recipe = cls._recipe(
            cls.meals, 40.0, cls.plate,
            [(cls.rice, 4.0, cls.kg), (cls.sambar, 6.0, cls.litre)], wastage=5.0,
        )
        cls.cook = new_test_user(cls.env, login='cook', groups='santhigiri_kitchen.group_kitchen_user')

    @classmethod
    def _recipe(cls, product, yield_qty, uom, lines, wastage=0.0, approve=True):
        recipe = cls.env['mrp.bom'].create({
            'product_tmpl_id': product.product_tmpl_id.id,
            'product_qty': yield_qty,
            'product_uom_id': uom.id,
            'consumption': 'flexible',
            'expected_wastage': wastage,
            'effective_date': fields.Date.today() - timedelta(days=30),
            'bom_line_ids': [
                fields.Command.create({'product_id': p.id, 'product_qty': q, 'product_uom_id': u.id})
                for p, q, u in lines
            ],
        })
        if approve:
            recipe.action_recipe_approve()
        return recipe

    def _stock(self, product, location, qty):
        self.env['stock.quant']._update_available_quantity(product, location, qty)

    def _qty(self, product, location):
        return product.with_context(location=location.id).qty_available

    def _cooking(self, product, batches=1.0, **vals):
        return self.env['kitchen.cooking'].create(dict({
            'product_id': product.id, 'batches': batches,
        }, **vals))

    # ------------------------------------------------------------------

    def test_setup_is_idempotent(self):
        again = self.company._kitchen_setup()
        self.assertEqual(again['ready'], self.ready)
        self.assertEqual(self.ready.kitchen_role, 'ready')
        self.assertEqual(self.kitchen.kitchen_role, 'preparation')
        self.assertTrue(again['cooking_type'].is_kitchen_cooking)

    def test_semi_finished_stays_in_kitchen(self):
        self._stock(self.dal, self.kitchen, 5.0)
        cooking = self._cooking(self.sambar, batches=2)
        self.assertTrue(cooking.name.startswith('COOK/'))
        self.assertEqual(cooking.bom_id, self.sambar_recipe)
        self.assertEqual(cooking.expected_qty, 20.0)
        self.assertEqual(cooking.output_location_id, self.kitchen)
        self.assertEqual(cooking.line_ids.expected_qty, 2.0)
        cooking.action_cook()
        self.assertEqual(cooking.state, 'done')
        self.assertEqual(cooking.production_id.state, 'done')
        self.assertAlmostEqual(self._qty(self.sambar, self.kitchen), 20.0)
        self.assertAlmostEqual(self._qty(self.dal, self.kitchen), 3.0)
        self.assertAlmostEqual(cooking.total_cost, 280.0)
        self.assertAlmostEqual(cooking.unit_cost, 14.0)

    def test_dish_goes_to_ready_food_with_actual_consumption(self):
        self._stock(self.rice, self.kitchen, 10.0)
        self._stock(self.sambar, self.kitchen, 10.0)
        cooking = self._cooking(self.meals)
        self.assertEqual(cooking.output_location_id, self.ready)
        rice_line = cooking.line_ids.filtered(lambda l: l.product_id == self.rice)
        rice_line.actual_qty = 4.1      # 2.5% over: inside the 5% wastage
        cooking.actual_qty = 39.0       # 2.5% under
        self.assertFalse(cooking.needs_reason)
        cooking.action_cook()
        self.assertAlmostEqual(self._qty(self.meals, self.ready), 39.0)
        self.assertAlmostEqual(self._qty(self.meals, self.kitchen), 0.0)
        self.assertAlmostEqual(self._qty(self.rice, self.kitchen), 5.9)
        self.assertAlmostEqual(self._qty(self.sambar, self.kitchen), 4.0)
        self.assertAlmostEqual(cooking.yield_variance_pct, -2.5)

    def test_variance_beyond_wastage_needs_reason(self):
        self._stock(self.rice, self.kitchen, 10.0)
        self._stock(self.sambar, self.kitchen, 10.0)
        cooking = self._cooking(self.meals)
        cooking.actual_qty = 30.0       # 25% short
        self.assertTrue(cooking.needs_reason)
        with self.assertRaises(UserError):
            cooking.action_cook()
        cooking.deviation_reason = 'Rice burnt at the bottom'
        cooking.action_cook()
        self.assertEqual(cooking.state, 'done')

    def _expiring_rice(self):
        """Rice tracked by batch: 10 kg expired yesterday, 5 kg good for a month."""
        self.rice.write({'tracking': 'lot', 'use_expiration_date': True, 'expiration_time': 180})
        now = fields.Datetime.now()
        lots = {}
        for name, days, qty in (('RICE-OLD', -1, 10.0), ('RICE-NEW', 30, 5.0)):
            lots[name] = self.env['stock.lot'].create({
                'name': name, 'product_id': self.rice.id, 'expiration_date': now + timedelta(days=days),
            })
            self.env['stock.quant']._update_available_quantity(self.rice, self.kitchen, qty, lot_id=lots[name])
        return lots

    def test_cooking_uses_unexpired_batches_only(self):
        lots = self._expiring_rice()
        self._stock(self.sambar, self.kitchen, 10.0)
        cooking = self._cooking(self.meals)
        rice_line = cooking.line_ids.filtered(lambda l: l.product_id == self.rice)
        self.assertEqual(rice_line.available_qty, 5.0)
        cooking.action_cook()
        used = cooking.production_id.move_raw_ids.filtered(lambda m: m.product_id == self.rice).move_line_ids
        self.assertEqual((used.lot_id, used.quantity), (lots['RICE-NEW'], 4.0))
        self.assertEqual(self.rice.with_context(location=self.kitchen.id, lot_id=lots['RICE-OLD'].id).qty_available, 10.0)

    def test_expired_ingredient_blocks_cooking(self):
        lots = self._expiring_rice()
        self.env['stock.quant']._update_available_quantity(self.rice, self.kitchen, -5.0, lot_id=lots['RICE-NEW'])
        self._stock(self.sambar, self.kitchen, 10.0)
        cooking = self._cooking(self.meals)
        with self.assertRaisesRegex(UserError, 'Raw Rice: needs 4.0 kg, Kitchen has 0.0'):
            cooking.action_cook()
        self.assertEqual(cooking.state, 'draft')

    def test_not_enough_kitchen_stock_blocks(self):
        self._stock(self.rice, self.kitchen, 1.0)
        self._stock(self.sambar, self.kitchen, 10.0)
        cooking = self._cooking(self.meals)
        with self.assertRaisesRegex(UserError, 'Material Requisition'):
            cooking.action_cook()
        self.assertEqual(cooking.state, 'draft')
        self.assertFalse(cooking.production_id)

    def test_recipe_version_by_effective_date(self):
        new = self.env['mrp.bom'].browse(self.sambar_recipe.action_recipe_new_version()['res_id'])
        self.assertEqual(new.recipe_version, 2)
        self.assertEqual(new.recipe_state, 'draft')
        new.write({
            'effective_date': fields.Date.today() + timedelta(days=1),
            'product_qty': 12.0,
        })
        new.action_recipe_approve()
        today = self._cooking(self.sambar)
        self.assertEqual(today.bom_id, self.sambar_recipe)
        tomorrow = self._cooking(self.sambar, date=fields.Date.today() + timedelta(days=1))
        self.assertEqual(tomorrow.bom_id, new)
        self.assertEqual(tomorrow.expected_qty, 12.0)

    def test_approved_recipe_is_locked(self):
        with self.assertRaises(UserError):
            self.sambar_recipe.product_qty = 11.0
        with self.assertRaises(UserError):
            self.sambar_recipe.bom_line_ids.product_qty = 2.0
        # Non-recipe fields stay editable.
        self.sambar_recipe.portion_size = '1 ladle'

    def test_draft_recipe_is_not_used(self):
        tea = self.env['product.product'].create({
            'name': 'Tea Decoction', 'is_storable': True, 'kitchen_item_type': 'semi',
            'uom_id': self.litre.id,
        })
        self._recipe(tea, 5.0, self.litre, [(self.dal, 0.1, self.kg)], approve=False)
        cooking = self._cooking(tea)
        self.assertFalse(cooking.bom_id)
        with self.assertRaisesRegex(UserError, 'no approved recipe'):
            cooking.action_cook()

    def test_cook_records_through_form_as_cook(self):
        self._stock(self.dal, self.kitchen, 2.0)
        form = Form(self.env['kitchen.cooking'].with_user(self.cook))
        form.product_id = self.sambar
        form.batches = 1
        self.assertEqual(form.expected_qty, 10.0)
        self.assertEqual(form.actual_qty, 10.0)
        with form.line_ids.edit(0) as line:
            line.actual_qty = 1.0
        cooking = form.save()
        cooking.action_cook()
        self.assertEqual(cooking.state, 'done')
        self.assertAlmostEqual(self._qty(self.sambar, self.kitchen), 10.0)

    def test_cooked_entry_cannot_be_deleted(self):
        self._stock(self.dal, self.kitchen, 2.0)
        cooking = self._cooking(self.sambar)
        cooking.action_cook()
        with self.assertRaises(UserError):
            cooking.unlink()
        with self.assertRaises(UserError):
            cooking.action_cancel()

    def test_board_shows_kitchen_stock(self):
        self._stock(self.meals, self.ready, 7.0)
        self._stock(self.sambar, self.kitchen, 3.0)
        self.assertAlmostEqual(self.meals.kitchen_ready_qty, 7.0)
        self.assertAlmostEqual(self.sambar.kitchen_stock_qty, 3.0)

    def test_item_lists_show_department_stock_only(self):
        main_store = self.env['stock.location']._get_main_store()
        self._stock(self.rice, main_store, 100.0)
        self._stock(self.rice, self.kitchen, 4.0)
        juice = self.company._kitchen_find_department('JUI')
        if juice:
            self._stock(self.rice, juice, 1.0)
        expected = 5.0 if juice else 4.0
        self.assertAlmostEqual(self.rice.product_tmpl_id.kitchen_stock_qty, expected)
        self.assertAlmostEqual(self.rice.kitchen_stock_qty, expected)
        self.assertAlmostEqual(self.rice.product_tmpl_id.kitchen_ready_qty, 0.0)

    def test_requisition_offers_raw_materials_only(self):
        Line = self.env['stores.requisition.line']
        domain = literal_eval(Line._fields['product_id'].domain)
        offered = self.env['product.product'].search(domain)
        self.assertIn(self.rice, offered)
        self.assertNotIn(self.sambar, offered)
        self.assertNotIn(self.meals, offered)
        # Store items that are not kitchen items (cleaning, packaging) stay.
        soap = self.env['product.product'].create({'name': 'Dish Wash Liquid', 'is_storable': True})
        self.assertIn(soap, self.env['product.product'].search(domain))
        requisition = self.env['stores.requisition'].create({
            'department_id': self.kitchen.id,
            'line_ids': [fields.Command.create({'product_id': self.sambar.id, 'requested_qty': 5.0})],
        })
        with self.assertRaisesRegex(ValidationError, 'cooked in the kitchen'):
            requisition.line_ids._check_department_allows_product()

    def test_made_to_order_dish_is_a_kit(self):
        dosa = self.env['product.product'].create({
            'name': 'Plain Dosa', 'kitchen_item_type': 'dish', 'dish_preparation': 'to_order',
            'is_storable': True, 'uom_id': self.plate.id,
        })
        self.assertFalse(dosa.is_storable)
        recipe = self._recipe(dosa, 1.0, self.plate, [(self.sambar, 0.1, self.litre)])
        self.assertEqual(recipe.type, 'phantom')
        board = self.env['ir.actions.act_window']._for_xml_id('santhigiri_kitchen.action_kitchen_cooking_board')
        self.assertNotIn(dosa, self.env['product.product'].search(literal_eval(board['domain'])))

        # Selling 3 dosas takes their sambar from the kitchen.
        self._stock(self.sambar, self.kitchen, 1.0)
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.env.ref('stock.picking_type_out').id,
            'location_id': self.kitchen.id,
            'location_dest_id': self.env.ref('stock.stock_location_customers').id,
            'move_ids': [fields.Command.create({
                'product_id': dosa.id, 'product_uom_qty': 3.0, 'product_uom': self.plate.id,
                'location_id': self.kitchen.id,
                'location_dest_id': self.env.ref('stock.stock_location_customers').id,
            })],
        })
        picking.action_confirm()
        self.assertEqual(picking.move_ids.product_id, self.sambar)
        picking.move_ids.quantity = 0.3
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertAlmostEqual(self._qty(self.sambar, self.kitchen), 0.7)

        # Switching to Batch Cooked brings back stock and a cooking recipe.
        dosa.dish_preparation = 'batch'
        self.assertTrue(dosa.is_storable)
        self.assertEqual(recipe.type, 'normal')
        # Track Inventory follows the preparation, whatever is ticked by hand.
        dosa.dish_preparation = 'to_order'
        dosa.is_storable = True
        self.assertFalse(dosa.is_storable)

    # ------------------------------------------------------------------

    def _recipe_file(self, rows):
        import base64
        import io

        import openpyxl
        wizard = self.env['kitchen.recipe.import'].create({})
        book = openpyxl.load_workbook(io.BytesIO(wizard._template_bytes()))
        self.assertEqual(book.sheetnames, ['Recipes', 'Example', 'How to Fill', 'Units'])
        sheet = book['Recipes']
        self.assertEqual(sheet['A1'].value, 'Dish / Item')
        for row in rows:
            sheet.append(row)
        buffer = io.BytesIO()
        book.save(buffer)
        wizard.write({'file': base64.b64encode(buffer.getvalue()), 'filename': 'recipes.xlsx'})
        return wizard

    def test_recipe_import(self):
        lemon = self.env['product.product'].create({
            'name': 'Lemon Rice', 'type': 'consu', 'kitchen_item_type': 'dish',
            'dish_preparation': 'to_order', 'uom_id': self.plate.id})
        # Mistakes: nothing is imported, every row is reported.
        bad = self._recipe_file([
            ['Lemon Rice', 10, '', '1 plate', 20, 2, 'Raw Rice', 2, 'L', ''],
            ['Lemon Rice', '', '', '', '', '', 'Lemon Juice', 1, '', ''],
            ['Raw Rice', 5, '', '', '', '', 'Toor Dal', 1, 'kg', ''],
        ])
        with self.assertRaises(UserError) as error:
            bad.action_import()
        message = str(error.exception)
        self.assertIn('Row 2: Raw Rice is in kg, it cannot be measured in L', message)
        self.assertIn('Row 3: ingredient "Lemon Juice" not found', message)
        self.assertIn('Row 4: Raw Rice is not a Dish or Semi-finished item', message)
        self.assertFalse(self.env['mrp.bom'].search([('product_tmpl_id', '=', lemon.product_tmpl_id.id)]))

        good = self._recipe_file([
            ['lemon  rice', 10, 'Plate', '1 plate - 250 g', 20, 2, 'RAW RICE', 2, 'kgs', 'Temper and mix.'],
            ['Lemon Rice', '', '', '', '', '', 'Toor Dal', 250, 'gm', ''],
            ['Sambar', 12, 'L', '', '', '', 'Toor Dal', 1.2, 'kg', ''],
        ])
        action = good.action_import()
        recipes = self.env['mrp.bom'].search(action['domain'])
        lemon_recipe = recipes.filtered(lambda b: b.product_tmpl_id == lemon.product_tmpl_id)
        self.assertEqual((lemon_recipe.product_qty, lemon_recipe.product_uom_id, lemon_recipe.recipe_state,
                          lemon_recipe.recipe_version, lemon_recipe.type, lemon_recipe.expected_wastage),
                         (10.0, self.plate, 'draft', 1, 'phantom', 2.0))     # Made to Order: Kit recipe
        self.assertEqual(lemon_recipe.portion_size, '1 plate - 250 g')
        self.assertEqual([(l.product_id, l.product_qty, l.product_uom_id.name) for l in lemon_recipe.bom_line_ids],
                         [(self.rice, 2.0, 'kg'), (self.dal, 250.0, 'g')])
        # Sambar was approved: a new version, the approved one untouched.
        sambar_v2 = recipes.filtered(lambda b: b.product_tmpl_id == self.sambar.product_tmpl_id)
        self.assertEqual((sambar_v2.recipe_version, sambar_v2.recipe_state, sambar_v2.product_qty), (2, 'draft', 12.0))
        self.assertEqual(self.sambar_recipe.product_qty, 10.0)
        self.assertIn('New version of an approved recipe (1): Sambar', good.result)
        # Imported again: the draft is replaced, not duplicated.
        again = self._recipe_file([['Lemon Rice', 12, '', '', '', '', 'Raw Rice', 2.4, '', '']])
        again.action_import()
        self.assertEqual(self.env['mrp.bom'].search_count([('product_tmpl_id', '=', lemon.product_tmpl_id.id)]), 1)
        self.assertEqual((lemon_recipe.product_qty, len(lemon_recipe.bom_line_ids)), (12.0, 1))
