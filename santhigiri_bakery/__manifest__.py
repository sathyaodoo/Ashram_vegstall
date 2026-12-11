# -*- coding: utf-8 -*-
{
    'name': 'Bakery',
    'version': '19.0.1.0.0',
    'category': 'Manufacturing/Manufacturing',
    'summary': 'Bakery - recipes, baking batches with expiry dates, sent to '
               'the Supermarket counter',
    'description': """
Bakery - Santhigiri Total Mart
==============================

Odoo 19 Community core only.

Process
-------
Main Store -> Material Requisition -> Bakery (ingredients)
-> Baking Entry (recipe) -> baked batch with an expiry date, kept in the
Bakery -> Send to Supermarket -> sold at the Supermarket counter.

Highlights
----------
* Bakery Items have versioned, approved recipes, like the Kitchen's.
* A Baking Entry uses the Kitchen's cooking engine (yield, ingredient
  variance, cost per unit) and gives each baked batch a batch number and an
  expiry date from the item's shelf life.
* Send to Supermarket moves finished items oldest batch first; expired
  batches are not sent.
* Its own app for the bakers: baking, recipes, stock, requests to the Main
  Store, transfers to the Supermarket, reports.
""",
    'author': 'Oskloud',
    'website': 'https://www.oskloud.com',
    'depends': [
        # Recipes and the cooking engine.
        'santhigiri_kitchen',
        # Where the bread goes.
        'santhigiri_supermarket',
    ],
    'data': [
        'security/bakery_security.xml',
        'security/ir.model.access.csv',
        'wizard/send_to_supermarket_views.xml',
        'report/batch_label.xml',
        'views/bakery_menus.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
