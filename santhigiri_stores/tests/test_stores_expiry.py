# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.addons.santhigiri_stores.tests.common import scope_out_institution_rules


@tagged('post_install', '-at_install')
class TestStoresExpiry(TransactionCase):
    """Batches with expiry dates: named at receipt, issued oldest expiry
    first, never issued once expired."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        scope_out_institution_rules(cls.env.company)
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.main_store = cls.env['stock.location']._get_main_store()
        cls.kitchen = cls.env.ref('santhigiri_stores.location_kitchen')
        cls.vendor = cls.env['res.partner'].create({'name': 'Dairy', 'supplier_rank': 1})
        category = cls.env['product.category'].create({
            'name': 'Perishables',
            'removal_strategy_id': cls.env.ref('product_expiry.removal_fefo').id,
        })
        cls.milk = cls.env['product.product'].create({
            'name': 'Milk', 'is_storable': True, 'purchase_ok': True, 'categ_id': category.id,
            'tracking': 'lot', 'use_expiration_date': True, 'expiration_time': 3,
            'standard_price': 50.0,
        })
        now = fields.Datetime.now()
        cls.lots = {}
        for name, days, qty in (('OLD', -1, 2.0), ('SOON', 2, 3.0), ('LATER', 10, 5.0)):
            lot = cls.env['stock.lot'].create({
                'name': name, 'product_id': cls.milk.id,
                'expiration_date': now + timedelta(days=days),
            })
            cls.env['stock.quant']._update_available_quantity(cls.milk, cls.main_store, qty, lot_id=lot)
            cls.lots[name] = lot

    def _requisition(self, qty):
        requisition = self.env['stores.requisition'].create({
            'department_id': self.kitchen.id,
            'line_ids': [fields.Command.create({'product_id': self.milk.id, 'requested_qty': qty})],
        })
        requisition.action_submit()
        requisition.action_approve()
        return requisition

    def _in_kitchen(self, lot):
        return self.milk.with_context(location=self.kitchen.id, lot_id=lot.id).qty_available

    def test_expired_stock_is_not_available(self):
        self.assertEqual(self.milk._stores_expired_qty(self.main_store), 2)
        self.assertEqual(self.milk._stores_usable_qty(self.main_store), 8)
        self.assertEqual(self._requisition(4).line_ids.available_qty, 8)

    def test_issue_takes_nearest_expiry_and_skips_expired(self):
        requisition = self._requisition(4)
        requisition._issue_quantities({requisition.line_ids: 4})
        self.assertEqual(requisition.state, 'issued')
        self.assertEqual(self._in_kitchen(self.lots['SOON']), 3)
        self.assertEqual(self._in_kitchen(self.lots['LATER']), 1)
        self.assertEqual(self._in_kitchen(self.lots['OLD']), 0)

    def test_cannot_issue_expired_stock(self):
        requisition = self._requisition(9)
        with self.assertRaisesRegex(UserError, r'Milk: needs 9.* 8.*2.* expired'), self.env.cr.savepoint():
            requisition._issue_quantities({requisition.line_ids: 9})
        self.env.invalidate_all()
        self.assertFalse(requisition.picking_ids)
        self.assertEqual(self.milk.with_context(location=self.kitchen.id).qty_available, 0)

    def _receive(self, expiry=None):
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [fields.Command.create({'product_id': self.milk.id, 'product_qty': 10})],
        })
        order.button_confirm()
        receipt = order._stores_create_grn()
        if expiry:
            receipt.move_ids.stores_expiry_date = expiry
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        self.assertEqual(receipt.state, 'done')
        return receipt

    def _local_date(self, value):
        return fields.Datetime.context_timestamp(self.env.user, value).date()

    def test_receipt_dates_the_batch_from_the_receipt_date(self):
        receipt = self._receive()
        received = fields.Date.context_today(receipt, receipt.scheduled_date)
        self.assertEqual(receipt.move_ids.stores_expiry_date, received + timedelta(days=3))
        lot = receipt.move_line_ids.lot_id
        self.assertEqual(lot.name, receipt.name)
        self.assertEqual(self._local_date(lot.expiration_date), received + timedelta(days=3))

    def test_receipt_takes_the_expiry_date_typed(self):
        on_pack = fields.Date.today() + timedelta(days=20)
        receipt = self._receive(expiry=on_pack)
        lot = receipt.move_line_ids.lot_id
        # Usable through the whole expiry day.
        self.assertEqual(self._local_date(lot.expiration_date), on_pack)
        self.assertEqual(fields.Datetime.context_timestamp(self.env.user, lot.expiration_date).hour, 23)

    def test_two_batches_of_one_item_keep_their_dates(self):
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [fields.Command.create({'product_id': self.milk.id, 'product_qty': 10})],
        })
        order.button_confirm()
        receipt = order._stores_create_grn()
        move = receipt.move_ids
        first = fields.Datetime.now() + timedelta(days=1)
        second = fields.Datetime.now() + timedelta(days=4)
        move.move_line_ids.unlink()
        self.env['stock.move.line'].create([{
            'move_id': move.id, 'picking_id': receipt.id, 'product_id': self.milk.id,
            'location_id': move.location_id.id, 'location_dest_id': move.location_dest_id.id,
            'lot_name': name, 'quantity': 5, 'expiration_date': date,
        } for name, date in (('MILK-A', first), ('MILK-B', second))])
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        dates = {l.lot_id.name: l.lot_id.expiration_date.date() for l in receipt.move_line_ids}
        self.assertEqual(dates, {'MILK-A': first.date(), 'MILK-B': second.date()})

    def test_expiry_date_follows_the_batch(self):
        curd = self.env['product.product'].create({
            'name': 'Curd', 'is_storable': True, 'purchase_ok': True,
            'tracking': 'lot', 'use_expiration_date': True, 'expiration_time': 3,
        })
        on_pack = fields.Date.today() + timedelta(days=5)
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [fields.Command.create({'product_id': curd.id, 'product_qty': 10})],
        })
        order.button_confirm()
        receipt = order._stores_create_grn()
        receipt.move_ids.stores_expiry_date = False
        with self.assertRaisesRegex(UserError, 'Enter the expiry date of: Curd'):
            receipt.button_validate()
        receipt.move_ids.stores_expiry_date = on_pack
        receipt.with_context(skip_backorder=True, picking_ids_not_to_backorder=receipt.ids).button_validate()
        lot = receipt.move_line_ids.lot_id
        self.assertIn(on_pack.strftime('%m/%d/%Y'), receipt.move_ids.stores_batches)

        # Issued to the Kitchen: same batch, same date.
        requisition = self.env['stores.requisition'].create({
            'department_id': self.kitchen.id,
            'line_ids': [fields.Command.create({'product_id': curd.id, 'requested_qty': 4})],
        })
        requisition.action_submit()
        requisition.action_approve()
        issue = requisition._issue_quantities({requisition.line_ids: 4})
        self.assertEqual(issue.move_line_ids.lot_id, lot)
        self.assertIn(lot.name, issue.move_ids.stores_batches)
        kitchen_quant = self.env['stock.quant'].search([
            ('product_id', '=', curd.id), ('location_id', '=', self.kitchen.id), ('quantity', '>', 0)])
        self.assertEqual((kitchen_quant.lot_id, kitchen_quant.quantity), (lot, 4))
        self.assertEqual(self._local_date(kitchen_quant.expiration_date), on_pack)

        # Back to the store unused, even once expired: still that batch.
        lot.write({'expiration_date': fields.Datetime.now() - timedelta(days=1),
                   'removal_date': fields.Datetime.now() - timedelta(days=1)})
        wizard = self.env['stores.department.return'].create({
            'department_id': self.kitchen.id, 'reason': 'Went sour',
            'line_ids': [fields.Command.create({'product_id': curd.id, 'product_qty': 1})],
        })
        returned = self.env['stock.picking'].browse(wizard.action_return()['res_id'])
        self.assertEqual(returned.state, 'done')
        self.assertEqual(returned.move_line_ids.lot_id, lot)
        self.assertEqual(curd.with_context(location=self.kitchen.id).qty_available, 3)

    def test_expiry_alerts_at_each_threshold_once(self):
        keeper = self.env['res.users'].create({
            'name': 'Alert Keeper', 'login': 'alert_keeper',
            'group_ids': [(6, 0, [self.env.ref('santhigiri_stores.group_stores_keeper').id])],
        })
        self.env.company.write({'stores_expiry_alert_days': '15,7,3', 'stores_expiry_alert_user_ids': [(6, 0, keeper.ids)]})
        Activity = self.env['mail.activity']

        def alerts(lot):
            return Activity.search([('res_model', '=', 'stock.lot'), ('res_id', '=', lot.id), ('user_id', '=', keeper.id)])

        self.env['stock.lot']._alert_date_exceeded()     # the scheduler's daily call
        # Odoo's own "Alert Date Reached" is not sent for these batches as well.
        self.assertFalse(Activity.search([('res_model', '=', 'stock.lot'), ('summary', '=', 'Alert Date Reached'),
                                          ('res_id', 'in', [l.id for l in self.lots.values()])]))
        # Expired yesterday, 2 days and 10 days left: one alert each, the nearest threshold.
        self.assertIn('Expired', alerts(self.lots['OLD']).summary)
        self.assertIn('Expires in 2 days', alerts(self.lots['SOON']).summary)
        self.assertIn('Expires in 10 days', alerts(self.lots['LATER']).summary)
        self.assertEqual(self.lots['SOON'].stores_expiry_alerted, '15,7,3')
        self.assertEqual(self.lots['LATER'].stores_expiry_alerted, '15')
        # Next day nothing new until another threshold is crossed.
        self.env['stock.lot']._stores_expiry_alerts()
        self.assertEqual(len(alerts(self.lots['LATER'])), 1)
        self.lots['LATER'].expiration_date = fields.Datetime.now() + timedelta(days=6)
        self.env['stock.lot']._stores_expiry_alerts()
        self.assertEqual(len(alerts(self.lots['LATER'])), 2)
        self.assertEqual(self.lots['SOON'].stores_days_left, 2)

    def _move(self, product, qty, src, dest, lot=None, days_ago=0):
        move = self.env['stock.move'].create({
            'product_id': product.id, 'product_uom_qty': qty, 'product_uom': product.uom_id.id,
            'location_id': src.id, 'location_dest_id': dest.id,
            'move_line_ids': [fields.Command.create({
                'product_id': product.id, 'quantity': qty, 'lot_id': lot.id if lot else False,
                'location_id': src.id, 'location_dest_id': dest.id,
            })],
            'picked': True,
        })
        move._action_done()
        if days_ago:
            move.move_line_ids.date = fields.Datetime.now() - timedelta(days=days_ago)
        return move

    def test_slow_and_non_moving_stock(self):
        customers = self.env.ref('stock.stock_location_customers')
        supplier = self.env.ref('stock.stock_location_suppliers')
        items = {}
        for name, sold_days_ago in (('Fast Soap', 2), ('Slow Soap', 40), ('Old Soap', 100), ('Unsold Soap', None)):
            item = self.env['product.product'].create({'name': name, 'is_storable': True, 'standard_price': 10})
            self._move(item, 10, supplier, self.main_store)
            if sold_days_ago is not None:
                self._move(item, 1, self.main_store, customers, days_ago=sold_days_ago)
            items[name] = item
        report = self.env['stores.stock.movement'].create({})
        report.action_view()
        rows = {l.product_id.name: l for l in report.line_ids if l.product_id in items.values()}
        self.assertEqual({n: r.status for n, r in rows.items()},
                         {'Fast Soap': 'moving', 'Slow Soap': 'slow', 'Old Soap': 'non_moving', 'Unsold Soap': 'never'})
        self.assertEqual(rows['Old Soap'].days_since_sale, 100)
        self.assertEqual((rows['Unsold Soap'].quantity, rows['Unsold Soap'].value), (10, 100))

    def test_batch_audit(self):
        curd = self.env['product.product'].create({
            'name': 'Audit Curd', 'is_storable': True, 'tracking': 'lot', 'use_expiration_date': True,
            'expiration_time': 10,
        })
        lot = self.env['stock.lot'].create({'name': 'CURD-1', 'product_id': curd.id})
        supplier = self.env.ref('stock.stock_location_suppliers')
        customers = self.env.ref('stock.stock_location_customers')
        loss = curd.property_stock_inventory
        self._move(curd, 10, supplier, self.main_store, lot)
        self._move(curd, 4, self.main_store, self.kitchen, lot)      # internal: not counted
        self._move(curd, 2, self.main_store, customers, lot)
        self._move(curd, 1, self.kitchen, loss, lot)
        report = self.env['stores.batch.audit'].create({})
        report.action_view()
        row = report.line_ids.filtered(lambda l: l.lot_id == lot)
        self.assertEqual(
            (row.received_qty, row.sold_qty, row.written_off_qty, row.on_hand_qty, row.variance_qty),
            (10, 2, 1, 7, 0))
        self.assertIn(self.kitchen.display_name, row.locations)
