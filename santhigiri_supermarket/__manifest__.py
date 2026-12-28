# -*- coding: utf-8 -*-
{
    'name': 'Supermarket',
    'version': '19.0.1.1.0',
    'category': 'Sales/Point of Sale',
    'summary': 'Supermarket - warehouse, barcode billing counter, batches '
               'by expiry and weighed fruit and vegetables',
    'description': """
Supermarket - Santhigiri Total Mart
===================================

Odoo 19 Community core only.

Process
-------
Purchase Order -> Main Store or Supermarket warehouse (Deliver To)
-> Main Store items reach the Supermarket by Material Requisition
-> one billing counter (POS) -> stock out.

The Supermarket app
-------------------
One app for the Supermarket staff, with only the Supermarket's records:
the counter and its sales, purchase orders delivering to the Supermarket,
stock on hand, requests to the Main Store, transfers in, receipts,
wastage, items, and the expiry / slow-moving / batch / sales reports.
Roles: Supermarket User (counter staff) and Supermarket Manager.

Set-up
------
Not automatic: a database may hold companies without a supermarket (the
Hospital). Run Stores > Configuration > Set Up Supermarket in the right
company, or scripts/load_supermarket_samples.py.

Highlights
----------
* Supermarket warehouse with its own receipts; its stock is a Stores
  department, so requisitions, Expiry Dates and the Stock Dashboard
  cover it.
* One counter: scan the barcode, MRP price with GST included.
* Batches are sold nearest expiry first without asking the cashier;
  expired batches are never sold.
* Weighed fruit and vegetables: the Yes Weigh scale's label (item code #
  weight in grams, e.g. 0000084#02170) is scanned and billed by weight
  at the rate in Odoo. Items > Export to Scale writes the price file the
  JHMA software loads into the scales.
* Price control: cashiers log in with a PIN and cannot change prices;
  a manager's PIN overrides. The selling rate can never exceed the MRP.
* Promotions (Odoo's Discount & Loyalty) run on the Supermarket counter only.
""",
    'author': 'Oskloud',
    'website': 'https://www.oskloud.com',
    'depends': [
        # Main Store, departments, requisitions, batches with expiry dates.
        'santhigiri_stores',
        'point_of_sale',
        'product_expiry',
        # Cashier PIN login: only managers change prices at the counter.
        'pos_hr',
        # Promotions, buy X get Y, discount codes and loyalty cards.
        'pos_loyalty',
    ],
    'data': [
        'security/supermarket_security.xml',
        'security/ir.model.access.csv',
        'data/barcode_sequence.xml',
        'data/barcode_rule.xml',
        'data/scale_params.xml',
        'views/supermarket_views.xml',
        'views/batch_margin_views.xml',
        'views/batch_mrp_views.xml',
        'views/scale_export_views.xml',
        'views/profitability_views.xml',
        'views/supermarket_menus.xml',
        'views/repack_views.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'santhigiri_supermarket/static/src/app/**/*',
        ],
        'web.assets_tests': [
            'santhigiri_supermarket/static/tests/tours/**/*',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
