# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, new_test_user, tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.addons.santhigiri_supermarket.models.product import ean13
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


def _item(env, company, name, **vals):
    return env['product.product'].create(dict({
        'name': name, 'type': 'consu', 'is_storable': True, 'available_in_pos': True,
        'company_id': company.id, 'taxes_id': [(5, 0, 0)],
    }, **vals))


@tagged('post_install', '-at_install')
class TestSupermarket(TestPoSCommon):
    """The Supermarket warehouse and its counter."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.env.user.group_ids |= cls.env.ref('santhigiri_stores.group_stores_manager') \
            | cls.env.ref('santhigiri_supermarket.group_supermarket_manager')
        company = cls.company
        warehouse = cls.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
        cls.main_store = cls.env['stock.location'].search([
            ('is_main_store', '=', True), ('company_id', '=', company.id)], limit=1)
        if not cls.main_store:
            cls.main_store = warehouse.lot_stock_id
            cls.main_store.write({'is_stores_location': True, 'is_main_store': True})
        setup = company._supermarket_setup()
        cls.warehouse, cls.shelf, cls.section = setup['warehouse'], setup['stock'], setup['section']
        cls.config = setup['pos']
        aisle = cls.env['pos.category'].create({'name': 'Packaged Foods', 'parent_id': cls.section.id})
        cls.config.iface_available_categ_ids |= aisle

        cls.ghee = _item(cls.env, company, 'Ghee 500 ml', list_price=420.0, pos_categ_ids=[(6, 0, aisle.ids)],
                         tracking='lot', use_expiration_date=True, expiration_time=270)
        kg = cls.env.ref('uom.product_uom_kgm')
        cls.carrot = _item(cls.env, company, 'Carrot', list_price=60.0, uom_id=kg.id,
                           pos_categ_ids=[(6, 0, aisle.ids)], supermarket_plu='8')

    def _batch(self, product, name, days, qty, location=None):
        lot = self.env['stock.lot'].create({
            'name': name, 'product_id': product.id, 'company_id': self.company.id,
            'expiration_date': fields.Datetime.now() + timedelta(days=days),
        })
        self.env['stock.quant']._update_available_quantity(product, location or self.shelf, qty, lot_id=lot)
        return lot

    def test_setup(self):
        self.assertEqual(self.warehouse.code, 'SMKT')
        self.assertTrue(self.shelf.is_stores_location)
        self.assertFalse(self.shelf.is_main_store)
        self.assertEqual(self.shelf.dept_code, 'SMK')
        self.assertEqual(self.shelf.removal_strategy_id.method, 'fefo')
        pos_type = self.warehouse.pos_type_id
        self.assertEqual(self.config.picking_type_id, pos_type)
        self.assertFalse(pos_type.use_create_lots or pos_type.use_existing_lots)
        cash = self.config.payment_method_ids.filtered('is_cash_count')
        self.assertEqual(len(cash), 1)
        self.assertEqual(cash.config_ids, self.config)
        # Cashiers log in with a PIN and cannot change prices.
        self.assertTrue(self.config.module_pos_hr and self.config.restrict_price_control)
        # Again: nothing new.
        again = self.company._supermarket_setup()
        self.assertEqual((again['warehouse'], again['pos']), (self.warehouse, self.config))
        # Purchase Orders still deliver to the Main Store unless told otherwise.
        order = self.env['purchase.order'].create({'partner_id': self.customer.id})
        self.assertNotEqual(order.picking_type_id, self.warehouse.in_type_id)

    def test_other_counters_do_not_show_the_supermarket(self):
        other = self.basic_config
        self.assertTrue(other.limit_categories)
        self.assertNotIn(self.section, other.iface_available_categ_ids)

    def test_counter_sells_nearest_expiry_without_asking(self):
        expired = self._batch(self.ghee, 'GHEE-EXP', -1, 2)
        soon = self._batch(self.ghee, 'GHEE-SOON', 3, 2)
        later = self._batch(self.ghee, 'GHEE-LATER', 30, 5)
        self.open_new_session()
        order = list(self._create_orders([{'pos_order_lines_ui_args': [(self.ghee, 3)]}]).values())[0]
        lines = order.picking_ids.move_line_ids
        self.assertEqual(order.picking_ids.state, 'done')
        self.assertEqual({l.lot_id: l.quantity for l in lines}, {soon: 2, later: 1})
        self.assertEqual(self.ghee.with_context(location=self.shelf.id, lot_id=expired.id).qty_available, 2)

    def test_weighed_item_label(self):
        # PLU as on the scale; the scale writes it in its label as a hex number.
        self.assertEqual(self.carrot.supermarket_plu, '8')
        self.assertEqual(self.carrot.barcode, '0000008#00000')
        parsed = self.company.nomenclature_id.parse_barcode('0000008#01250')      # 1.250 kg of carrot
        self.assertEqual((parsed['type'], parsed['value'], parsed['base_code']), ('weight', 1.25, self.carrot.barcode))
        # The real label from the Yes Weigh scale: TOMATO (PLU 54) 2.170 kg at Rs 42, printed 0000084#02170.
        kg = self.env.ref('uom.product_uom_kgm')
        tomato = _item(self.env, self.company, 'TOMATO', list_price=42.0, uom_id=kg.id, supermarket_plu='054')
        self.assertEqual(tomato.supermarket_plu, '54')
        parsed = self.company.nomenclature_id.parse_barcode('0000084#02170')
        self.assertEqual((parsed['type'], parsed['value']), ('weight', 2.17))
        self.assertEqual(self.env['product.product'].search([('barcode', '=', parsed['base_code'])]), tomato)
        self.assertAlmostEqual(parsed['value'] * tomato.lst_price, 91.14)
        # A scale writing its PLU as it is: the barcodes follow the setting.
        self.env['ir.config_parameter'].sudo().set_param('santhigiri_supermarket.scale_label_code', 'decimal')
        self.env['product.template']._supermarket_refresh_scale_barcodes()
        self.assertEqual(tomato.barcode, '0000054#00000')
        self.env['ir.config_parameter'].sudo().set_param('santhigiri_supermarket.scale_label_code', 'hex')
        self.env['product.template']._supermarket_refresh_scale_barcodes()
        self.assertEqual(tomato.barcode, '0000084#00000')
        # One code per item, however it is typed; codes are numbers only.
        with self.assertRaises(Exception), self.cr.savepoint():
            _item(self.env, self.company, 'Tomato Hybrid', uom_id=kg.id, supermarket_plu='0054')
        with self.assertRaises(ValidationError), self.cr.savepoint():
            tomato.supermarket_plu = 'TOM'
        # Packed items with a PLU keep their own barcode.
        pickle = _item(self.env, self.company, 'Santhigiri Lemon Pickle 150gm', list_price=40.0,
                       barcode='1086040', supermarket_plu='604')
        self.assertEqual(pickle.barcode, '1086040')
        self.assertEqual(self.company.nomenclature_id.parse_barcode('2000000026961')['type'], 'product')

    def test_export_to_scale(self):
        import base64
        kg = self.env.ref('uom.product_uom_kgm')
        tomato = _item(self.env, self.company, 'TOMATO', list_price=42.0, uom_id=kg.id, supermarket_plu='54')
        gst5 = self.env['account.tax'].create({
            'name': 'GST 5 Incl test', 'amount': 5, 'price_include_override': 'tax_included',
            'company_id': self.company.id})
        pickle = _item(self.env, self.company, 'Mango Pickle, 300gm', list_price=65.0, barcode='1086077',
                       supermarket_plu='605', taxes_id=[(6, 0, gst5.ids)])

        def export(**vals):
            wizard = self.env['supermarket.scale.export'].create(vals)
            wizard.action_export()
            return wizard, base64.b64decode(wizard.file).decode().split('\r\n')

        # New items are sent; then only what changes.
        self.assertTrue(tomato.product_tmpl_id.supermarket_scale_changed)
        wizard, lines = export()
        self.assertTrue(wizard.filename.startswith('plu_'))
        self.assertIn('54,54,,TOMATO,42.00,1,30,2,0', lines)
        self.assertIn('8,8,,Carrot,60.00,1,30,2,0', lines)
        self.assertIn('605,605,1086077,Mango Pickle 300gm,65.00,2,30,2,500', lines)
        self.assertEqual(wizard.item_count, 3)
        self.assertFalse(tomato.product_tmpl_id.supermarket_scale_changed)
        with self.assertRaises(UserError):
            export()
        # Saving the same rate is no change; a new rate is.
        tomato.product_tmpl_id.list_price = 42.0
        pickle.product_tmpl_id.write({'list_price': 65.0, 'supermarket_mrp': 70.0})
        self.assertFalse(tomato.product_tmpl_id.supermarket_scale_changed)
        tomato.product_tmpl_id.list_price = 40.0
        self.assertTrue(tomato.product_tmpl_id.supermarket_scale_changed)
        self.assertEqual(self.env['supermarket.scale.export'].create({}).changed_count, 1)
        wizard, lines = export()
        self.assertEqual([l for l in lines if l], ['54,54,,TOMATO,40.00,1,30,2,0'])
        # All Items: the whole list, e.g. for a new scale.
        wizard, lines = export(export_all=True)
        self.assertEqual(wizard.item_count, 3)
        # Saved to a folder as well, remembered for the next export.
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            wizard, lines = export(export_all=True, folder=folder)
            self.assertTrue(os.path.isfile(wizard.saved_path))
            with open(wizard.saved_path, 'rb') as handle:
                self.assertEqual(handle.read(), base64.b64decode(wizard.file))
            self.assertEqual(self.company.supermarket_scale_folder, folder)
            self.assertEqual(self.env['supermarket.scale.export'].create({}).folder, folder)
            # Saved as soon as it is set, even without making a file; changed the same way.
            with tempfile.TemporaryDirectory() as other:
                self.env['supermarket.scale.export'].create({'folder': other}).action_save_folder()
                self.assertEqual(self.company.supermarket_scale_folder, other)
                self.env['supermarket.scale.export'].create({}).write({'folder': folder})
                self.assertEqual(self.company.supermarket_scale_folder, folder)
        with self.assertRaises(UserError):
            export(export_all=True, folder='/no/such/folder')
        self.assertEqual(self.company.supermarket_scale_folder, folder)

    def test_price_list_screen(self):
        """Today's Rates as the old Price List (Advanced): cost and margins set the rates."""
        kg = self.env.ref('uom.product_uom_kgm')
        gst5 = self.env['account.tax'].create({
            'name': '5% GST S (Incl.) test', 'amount': 5.0, 'type_tax_use': 'sale',
            'price_include_override': 'tax_included', 'company_id': self.company.id})
        grapes = _item(self.env, self.company, 'JUICE GRAPES', list_price=126.0, uom_id=kg.id,
                       supermarket_plu='29', taxes_id=[(6, 0, gst5.ids)],
                       pos_categ_ids=[(6, 0, self.section.ids)]).product_tmpl_id
        grapes.write({'supermarket_wholesale_price': 115.5})
        self.assertEqual(grapes.supermarket_gst, 5.0)
        # First cost: the rates stay, the margins are worked out from them (on the rate without GST).
        grapes.supermarket_scale_changed = False
        grapes.supermarket_last_cost = 100.0
        self.assertEqual(grapes.list_price, 126.0)
        self.assertEqual((grapes.supermarket_margin, grapes.supermarket_wholesale_margin,
                          grapes.supermarket_shop_margin), (20.0, 10.0, 0.0))
        self.assertFalse(grapes.supermarket_scale_changed)
        # New cost: the rates follow their margins, to the rupee: 110 x 1.20 x 1.05 = 138.60 -> 139.
        grapes.supermarket_last_cost = 110.0
        self.assertEqual((grapes.list_price, grapes.supermarket_wholesale_price), (139.0, 127.0))
        self.assertEqual(grapes.supermarket_shop_price, 0.0)          # no Shop rate yet
        self.assertTrue(grapes.supermarket_scale_changed)
        wholesale = self.env['product.pricelist'].search([('name', '=', 'Wholesale')])
        self.assertEqual(wholesale._get_product_price(grapes.product_variant_id, 1.0), 127.0)
        # A margin sets its own rate only: Shop 15% = 110 x 1.15 x 1.05 = 132.83 -> 133.
        grapes.supermarket_shop_margin = 15.0
        self.assertEqual((grapes.supermarket_shop_price, grapes.list_price), (133.0, 139.0))
        # Never above the MRP: capped, the margin shows what is left.
        grapes.supermarket_mrp = 140.0
        grapes.supermarket_margin = 25.0                              # 144.38 -> MRP 140
        self.assertEqual(grapes.list_price, 140.0)
        self.assertEqual(grapes.supermarket_margin, 21.21)            # 133.33 / 110
        # A rate set on the item form: its margin follows.
        grapes.list_price = 126.0
        self.assertEqual(grapes.supermarket_margin, 9.09)
        # A purchase receipt sets the cost; the rates follow.
        vendor = self.env['res.partner'].create({'name': 'Fruit Market'})
        order = self.env['purchase.order'].create({
            'partner_id': vendor.id, 'picking_type_id': self.warehouse.in_type_id.id,
            'order_line': [fields.Command.create({'product_id': grapes.product_variant_id.id, 'product_qty': 5,
                                                  'price_unit': 100.0, 'tax_ids': [(5, 0, 0)]})],
        })
        order.button_confirm()
        receipt = order._stores_create_grn()
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        self.assertEqual(grapes.supermarket_last_cost, 100.0)
        self.assertEqual(grapes.list_price, 115.0)                    # 100 x 1.0909 x 1.05 = 114.55
        self.assertEqual(grapes.supermarket_wholesale_price, 116.0)   # 100 x 1.10 x 1.05 = 115.50

    def test_repacking(self):
        """5 kg honey packed into 19 jars of 250 g: stock, batch expiry, cost per pack, rates, labels."""
        kg = self.env.ref('uom.product_uom_kgm')
        honey = _item(self.env, self.company, 'Honey (bulk)', uom_id=kg.id, tracking='lot',
                      use_expiration_date=True, expiration_time=365,
                      pos_categ_ids=[(6, 0, self.section.ids)])
        jar = _item(self.env, self.company, 'Honey 250 g', tracking='lot', list_price=120.0,
                    pos_categ_ids=[(6, 0, self.section.ids)],
                    supermarket_repack_from_id=honey.id, supermarket_repack_size=0.25)
        self.assertTrue(jar.barcode)                                  # in-store barcode for the sticker
        cover = self.env['product.product'].create({'name': 'Jar 250 g', 'type': 'consu',
                                                    'company_id': self.company.id})
        vendor = self.env['res.partner'].create({'name': 'Bee Farm'})
        order = self.env['purchase.order'].create({
            'partner_id': vendor.id, 'picking_type_id': self.warehouse.in_type_id.id,
            'order_line': [fields.Command.create({'product_id': honey.id, 'product_qty': 5, 'price_unit': 400.0,
                                                  'tax_ids': [(5, 0, 0)]})],
        })
        order.button_confirm()
        receipt = order._stores_create_grn()
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        bulk_lot = receipt.move_line_ids.lot_id
        self.assertEqual(honey.supermarket_last_cost, 400.0)

        with Form(self.env['supermarket.repack']) as form:
            form.bulk_product_id = honey
            self.assertEqual(form.bulk_cost, 400.0)
            self.assertEqual(len(form.line_ids), 1)                   # its pack comes up
            form.bulk_qty = 5.0
            with form.line_ids.edit(0) as line:
                self.assertEqual(line.size, 0.25)
                line.qty = 19
            with form.material_ids.new() as material:
                material.product_id = cover
                material.qty = 19
                material.cost = 5.0
        entry = form.save()
        self.assertEqual(entry.location_id, self.shelf)
        self.assertEqual((entry.packed_qty, entry.loss_qty, entry.loss_pct), (4.75, 0.25, 5.0))
        self.assertEqual(entry.total_cost, 2095.0)                    # 5 x 400 + 19 x 5
        entry.line_ids.qty = 21
        with self.assertRaises(UserError):                            # 5.25 kg in packs from 5 kg
            entry.action_done()
        entry.line_ids.qty = 19
        entry.action_done()
        self.assertEqual(entry.state, 'done')
        self.assertEqual(honey.with_context(location=self.shelf.id).qty_available, 0.0)
        self.assertEqual(jar.with_context(location=self.shelf.id).qty_available, 19.0)
        self.assertEqual(entry.lot_ids, bulk_lot)
        pack_lot = entry.line_ids.lot_id
        self.assertEqual(pack_lot.name, entry.name)
        self.assertEqual(pack_lot.expiration_date, bulk_lot.expiration_date)   # expires with the bulk
        # Cost per pack, loss and jar included: its Latest Cost; its rate follows a margin.
        self.assertAlmostEqual(entry.line_ids.unit_cost, 2095.0 / 19, places=2)
        self.assertAlmostEqual(jar.supermarket_last_cost, 110.26, places=2)
        self.assertEqual(jar.list_price, 120.0)                       # first cost: rate kept,
        self.assertEqual(jar.supermarket_margin, 8.83)                # margin worked out
        jar.product_tmpl_id.supermarket_margin = 20.0
        self.assertEqual(jar.list_price, 132.0)                       # 110.26 x 1.20 = 132.32
        # Not enough bulk left: refused.
        again = entry.copy({'bulk_qty': 1.0})
        with self.assertRaises(UserError):
            again.action_done()
        # One sticker per jar.
        rows = entry._label_rows()
        self.assertEqual(len(rows), 19)
        self.assertEqual((rows[0]['barcode'], rows[0]['rate'], rows[0]['batch']), (jar.barcode, 132.0, entry.name))
        html = self.env['ir.actions.report']._render_qweb_html(
            'santhigiri_supermarket.report_repack_labels', entry.ids)[0]
        self.assertIn(b'Honey 250 g', html)

    def test_purchase_delivered_to_the_supermarket(self):
        vendor = self.env['res.partner'].create({'name': 'Dairy'})
        order = self.env['purchase.order'].create({
            'partner_id': vendor.id, 'picking_type_id': self.warehouse.in_type_id.id,
            'order_line': [fields.Command.create({'product_id': self.ghee.id, 'product_qty': 6})],
        })
        order.button_confirm()
        receipt = order._stores_create_grn()
        self.assertEqual(receipt.location_dest_id, self.shelf)
        self.assertTrue(receipt.move_ids.stores_expiry_date)
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        self.assertEqual(self.ghee.with_context(location=self.shelf.id).qty_available, 6)

    def test_batch_margin_brs_example(self):
        # BRS 11.3: tomato bought on day 1 at Rs 10/kg, sold on day 3 at Rs 40/kg.
        kg = self.env.ref('uom.product_uom_kgm')
        tomato = _item(self.env, self.company, 'Tomato', list_price=20.0, uom_id=kg.id, supermarket_plu='00021',
                       pos_categ_ids=[(6, 0, self.section.ids)],
                       tracking='lot', use_expiration_date=True, expiration_time=7)
        vendor = self.env['res.partner'].create({'name': 'Farm'})
        order = self.env['purchase.order'].create({
            'partner_id': vendor.id, 'picking_type_id': self.warehouse.in_type_id.id,
            'order_line': [fields.Command.create({'product_id': tomato.id, 'product_qty': 10, 'price_unit': 10.0,
                                                  'tax_ids': [(5, 0, 0)]})],
        })
        order.button_confirm()
        receipt = order._stores_create_grn()
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        lot = receipt.move_line_ids.lot_id
        self.assertEqual(lot.supermarket_purchase_rate, 10.0)        # locked at the receipt
        self.assertEqual(lot.supermarket_purchase_date, fields.Date.context_today(lot))
        lot.supermarket_purchase_date = fields.Date.context_today(lot) - timedelta(days=2)

        # The market moved: today's rate goes to Rs 40, and the change is kept.
        tomato.product_tmpl_id.list_price = 40.0
        history = tomato.product_tmpl_id.supermarket_rate_ids
        self.assertEqual((history.old_rate, history.new_rate), (20.0, 40.0))
        self.assertEqual(tomato.product_tmpl_id.supermarket_last_cost, 10.0)

        self.open_new_session()
        self._create_orders([{'pos_order_lines_ui_args': [(tomato, 2)]}])
        report = self.env['supermarket.batch.margin'].create({'location_ids': [(6, 0, self.shelf.ids)]})
        report.action_view()
        row = report.line_ids.filtered(lambda l: l.lot_id == lot)
        self.assertTrue(row.is_weighed)
        self.assertEqual((row.purchase_rate, row.sold_qty, row.avg_selling_rate, row.margin_per_unit,
                          row.margin, row.days_held, row.on_hand_qty),
                         (10.0, 2.0, 40.0, 30.0, 60.0, 2, 8.0))

    def test_profitability_sales_wastage_and_counts(self):
        self.ghee.standard_price = 300.0
        self.carrot.standard_price = 40.0
        self._batch(self.ghee, 'GHEE-P1', 60, 5)
        self.env['stock.quant']._update_available_quantity(self.carrot, self.shelf, 10)
        self.open_new_session()
        self._create_orders([{'pos_order_lines_ui_args': [(self.ghee, 2)]}])

        # One ghee written off, half a kilo of carrot found short at the count.
        scrap = self.env['stock.scrap'].create({
            'product_id': self.ghee.id, 'scrap_qty': 1, 'location_id': self.shelf.id,
            'lot_id': self.env['stock.lot'].search([('name', '=', 'GHEE-P1')]).id,
        })
        scrap.do_scrap()
        manager = new_test_user(self.env, login='smkt_count_mgr', company_id=self.company.id,
                                company_ids=[(6, 0, self.company.ids)],
                                groups='santhigiri_supermarket.group_supermarket_manager')
        count = self.env['stores.stock.count'].with_user(manager).create({
            'location_id': self.shelf.id, 'scope': 'items', 'product_ids': [(6, 0, self.carrot.ids)],
        })
        count.action_load()
        count.line_ids.write({'counted_qty': 9.5, 'reason': 'weight'})
        count.action_submit()
        count.action_approve()                      # the Supermarket Manager approves its own shelf
        self.assertEqual(count.state, 'done')
        self.assertEqual(self.carrot.with_context(location=self.shelf.id).qty_available, 9.5)

        rows = self.env['supermarket.profitability'].search(
            [('product_id', 'in', (self.ghee | self.carrot).ids)])
        self.assertEqual(sorted(rows.mapped('kind')), ['count', 'sale', 'wastage'])
        totals = {name: sum(rows.mapped(name)) for name in
                  ('sales', 'cost', 'gross_margin', 'wastage', 'count_variance', 'net_profit')}
        self.assertEqual(totals, {'sales': 840.0, 'cost': 600.0, 'gross_margin': 240.0,
                                  'wastage': 300.0, 'count_variance': -20.0, 'net_profit': -80.0})
        sale = rows.filtered(lambda r: r.kind == 'sale')
        self.assertEqual((sale.quantity, sale.section_id), (2.0, self.ghee.pos_categ_ids[:1]))

    def test_selling_rate_never_above_mrp(self):
        template = self.ghee.product_tmpl_id
        template.supermarket_mrp = 450.0
        template.list_price = 450.0                     # at the MRP is fine
        with self.assertRaisesRegex(ValidationError, 'above the MRP'):
            template.list_price = 460.0
        with self.assertRaisesRegex(ValidationError, 'above the MRP'):
            template.supermarket_mrp = 400.0
        template.supermarket_mrp = 0.0                  # no MRP printed: no limit
        template.list_price = 500.0
        # Prices without GST: the customer's price with 5% GST is what counts.
        gst = self.env['account.tax'].create({'name': 'GST 5% test', 'amount': 5, 'company_id': self.company.id})
        template.write({'list_price': 400.0, 'taxes_id': [(6, 0, gst.ids)], 'supermarket_mrp': 420.0})
        with self.assertRaisesRegex(ValidationError, 'with GST 420.0 is above the MRP 410'):
            template.supermarket_mrp = 410.0

    def test_promotions_run_on_the_supermarket_counter_only(self):
        action = self.company.action_supermarket_promotions()
        Program = self.env['loyalty.program'].with_context(action['context'])
        program = Program.create({
            'name': 'Ghee Week: 10% off', 'program_type': 'promotion', 'trigger': 'auto',
            'rule_ids': [fields.Command.create({'product_ids': [(6, 0, self.ghee.ids)], 'minimum_qty': 1})],
            'reward_ids': [fields.Command.create({'reward_type': 'discount', 'discount': 10,
                                                  'discount_applicability': 'specific',
                                                  'discount_product_ids': [(6, 0, self.ghee.ids)]})],
        })
        self.assertEqual(program.pos_config_ids, self.config)
        self.assertIn(program, self.env['loyalty.program'].search(action['domain']))
        self.assertIn(program, self.config._get_program_ids())
        self.assertNotIn(program, self.basic_config._get_program_ids())

    def test_instore_barcodes(self):
        aisle = self.config.iface_available_categ_ids.filtered(lambda c: c.parent_id == self.section)[:1]
        honey = self.env['product.template'].create({'name': 'Honey Repacked 250 g', 'pos_categ_ids': [(6, 0, aisle.ids)]})
        self.assertTrue(honey.barcode.startswith('20'))
        self.assertEqual(len(honey.barcode), 13)
        parsed = self.company.nomenclature_id.parse_barcode(honey.barcode)
        self.assertEqual((parsed['type'], parsed['base_code']), ('product', honey.barcode))
        # Scale items keep their weight barcode; items elsewhere get none.
        self.assertEqual(self.carrot.barcode, '0000008#00000')
        office = self.env['product.template'].create({'name': 'Office Paper'})
        self.assertFalse(office.barcode)
        # The button fills the gaps, never twice the same code.
        older = self.env['product.template'].with_context(supermarket_no_auto_barcode=True).create(
            [{'name': 'Old Item %s' % i, 'pos_categ_ids': [(6, 0, aisle.ids)]} for i in range(3)])
        self.assertFalse(any(older.mapped('barcode')))
        (older | honey | self.carrot.product_tmpl_id).action_supermarket_generate_barcode()
        codes = older.mapped('barcode') + [honey.barcode]
        self.assertTrue(all(codes))
        self.assertEqual(len(set(codes)), 4)
        self.assertEqual(self.carrot.barcode, '0000008#00000')

    def test_requisition_from_the_main_store(self):
        main_batch = self._batch(self.ghee, 'GHEE-MAIN', 60, 10, location=self.main_store)
        requisition = self.env['stores.requisition'].with_company(self.company).create({
            'department_id': self.shelf.id,
            'location_src_id': self.main_store.id,
            'line_ids': [fields.Command.create({'product_id': self.ghee.id, 'requested_qty': 4})],
        })
        requisition.action_submit()
        requisition.action_approve()
        issue = requisition._issue_quantities({requisition.line_ids: 4})
        self.assertEqual(issue.location_dest_id, self.shelf)
        self.assertEqual(issue.move_line_ids.lot_id, main_batch)
        self.assertEqual(self.ghee.with_context(location=self.shelf.id).qty_available, 4)


@tagged('post_install', '-at_install')
class TestSupermarketCounterTour(TestPointOfSaleHttpCommon):

    def test_scan_and_pay(self):
        company = self.env.company
        setup = company._supermarket_setup()
        config = setup['pos']
        aisle = self.env['pos.category'].create({'name': 'Tour Aisle', 'parent_id': setup['section'].id})
        config.iface_available_categ_ids |= aisle
        kg = self.env.ref('uom.product_uom_kgm')
        _item(self.env, company, 'Carrot', list_price=60.0, uom_id=kg.id,
              pos_categ_ids=[(6, 0, aisle.ids)], supermarket_plu='8')
        _item(self.env, company, 'TOMATO', list_price=42.0, uom_id=kg.id,
              pos_categ_ids=[(6, 0, aisle.ids)], supermarket_plu='54')
        _item(self.env, company, 'Santhigiri Lemon Pickle 150gm', list_price=40.0, barcode='1086040',
              pos_categ_ids=[(6, 0, aisle.ids)], supermarket_plu='604')
        ghee = _item(self.env, company, 'Ghee 500 ml', list_price=420.0, pos_categ_ids=[(6, 0, aisle.ids)],
                     barcode=ean13('200000000001'))
        self.env['stock.quant']._update_available_quantity(ghee, setup['stock'], 5)
        cashier = self.env['hr.employee'].sudo().create({'name': 'Cashier Tom', 'pin': '5555', 'company_id': company.id})
        config.sudo().basic_employee_ids = cashier
        self.start_pos_tour('santhigiri_supermarket_counter', pos_config=config, login='pos_admin')
        order = self.env['pos.order'].search([('config_id', '=', config.id)])
        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.employee_id, cashier)
        self.assertEqual(sorted(order.lines.mapped(lambda l: (l.product_id.name, l.qty))),
                         [('Carrot', 1.25), ('Ghee 500 ml', 1.0), ('Santhigiri Lemon Pickle 150gm', 1.0),
                          ('TOMATO', 2.17)])
        self.assertAlmostEqual(order.amount_total, 626.14)
        self.assertEqual(ghee.with_context(location=setup['stock'].id).qty_available, 4)


@tagged('post_install', '-at_install')
class TestSupermarketApp(TestPoSCommon):
    """The Supermarket app shows staff only the Supermarket's records."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        company = cls.company
        warehouse = cls.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
        cls.main_store = cls.env['stock.location'].search([
            ('is_main_store', '=', True), ('company_id', '=', company.id)], limit=1)
        if not cls.main_store:
            cls.main_store = warehouse.lot_stock_id
            cls.main_store.write({'is_stores_location': True, 'is_main_store': True})
        cls.kitchen = cls.env['stock.location'].create({
            'name': 'Kitchen', 'usage': 'internal', 'company_id': company.id,
            'location_id': warehouse.view_location_id.id, 'is_stores_location': True,
        })
        setup = company._supermarket_setup()
        cls.shelf = setup['stock']
        cls.cashier = cls.env['res.users'].create({
            'name': 'Counter Staff', 'login': 'counter_staff',
            'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
            'group_ids': [(6, 0, [cls.env.ref('santhigiri_supermarket.group_supermarket_user').id])],
        })
        cls.tea = _item(cls.env, company, 'Tea 250 g', list_price=140.0)
        cls.env['stock.quant']._update_available_quantity(cls.tea, cls.shelf, 5)
        cls.env['stock.quant']._update_available_quantity(cls.tea, cls.kitchen, 3)
        cls.env['stock.quant']._update_available_quantity(cls.tea, cls.main_store, 20)

    def test_staff_see_the_app_not_stores_departments(self):
        env = self.env(user=self.cashier, context=dict(self.env.context, allowed_company_ids=self.company.ids))
        menus = env['ir.ui.menu']._visible_menu_ids()
        self.assertIn(self.env.ref('santhigiri_supermarket.menu_supermarket_root').id, menus)
        self.assertIn(self.env.ref('santhigiri_supermarket.menu_supermarket_requisitions').id, menus)
        self.assertNotIn(self.env.ref('santhigiri_supermarket.menu_supermarket_receipts').id, menus)
        self.assertTrue(self.shelf.is_supermarket)

        # Request from the Main Store, without being the Supermarket's department user.
        action = env.company.action_supermarket_requisitions()
        requisition = env['stores.requisition'].with_context(action['context']).create({
            'line_ids': [fields.Command.create({'product_id': self.tea.id, 'requested_qty': 4})],
        })
        self.assertEqual(requisition.department_id, self.shelf)
        requisition.action_submit()
        self.assertEqual(env['stores.requisition'].search(action['domain']), requisition)

        # Reports: the Supermarket's stock only.
        report = env['stores.stock.movement'].browse(env.company.action_supermarket_slow_moving()['domain'][0][2])
        lines = env['stores.stock.movement.line'].search([('report_id', '=', report.id)])
        self.assertEqual(lines.location_id, self.shelf)
        self.assertEqual(lines.filtered(lambda l: l.product_id == self.tea).quantity, 5)

    def test_staff_report_damage_and_manager_approves(self):
        env = self.env(user=self.cashier, context=dict(self.env.context, allowed_company_ids=self.company.ids))
        action = env.company.action_supermarket_damage()
        damage = env['stores.damage'].with_context(action['context']).create({
            'line_ids': [fields.Command.create({'product_id': self.tea.id, 'quantity': 1, 'reason': 'broken'})],
        })
        self.assertEqual(damage.location_id, self.shelf)
        self.assertEqual(env['stores.damage'].search(action['domain']), damage)
        manager = self.env['res.users'].create({
            'name': 'Supermarket Boss', 'login': 'smkt_boss',
            'company_id': self.company.id, 'company_ids': [(6, 0, self.company.ids)],
            'group_ids': [(6, 0, [self.env.ref('santhigiri_supermarket.group_supermarket_manager').id])],
        })
        damage = damage.with_user(manager)
        damage.line_ids.disposition = 'scrap'
        damage.action_submit()
        damage.action_approve()
        self.assertEqual(damage.state, 'done')
        self.assertEqual(self.tea.with_context(location=self.shelf.id).qty_available, 4)
