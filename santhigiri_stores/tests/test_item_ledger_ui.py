# -*- coding: utf-8 -*-
from odoo.tests import HttpCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestItemLedgerUi(HttpCase):

    def test_dashboard_loads(self):
        rice = self.env['product.product'].create({'name': 'Ledger Rice', 'is_storable': True})
        store = self.env['stock.location']._get_main_store()
        self.env['stock.quant']._update_available_quantity(rice, store, 3)
        self.env['stock.quant'].create({
            'product_id': rice.id, 'location_id': store.id, 'inventory_quantity': 7,
        }).action_apply_inventory()
        # A Store Keeper, as in real use; admin would also get the
        # onboarding tours of a database without demo data.
        new_test_user(self.env, login='ledger_keeper', password='ledger_keeper',
                      groups='santhigiri_stores.group_stores_keeper')
        # Fails on any JS error; ready once the ledger table has rendered
        # (the ready code must evaluate to exactly true).
        self.browser_js(
            '/odoo/stores-dashboard',
            "console.log('test successful')",
            ready="!!document.querySelector('.o_il_table .o_il_row')",
            login='ledger_keeper',
        )
