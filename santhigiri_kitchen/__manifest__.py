# -*- coding: utf-8 -*-
{
    'name': 'Kitchen',
    'version': '19.0.1.0.0',
    'category': 'Manufacturing/Manufacturing',
    'summary': 'Restaurant Kitchen - Recipes, Cooking Entries and Ready Food '
               'stock',
    'description': """
Kitchen - Santhigiri Restaurant Management System
=================================================

Everything the restaurant kitchen does, on Odoo 19 Community core only.

Process
-------
Main Store -> Material Requisition -> Kitchen (raw material stock)
-> Cooking Entry (recipe) -> Ready Food stock -> Table order (POS)

Restaurant POS: batch dishes are sold from Ready Food, a Made to Order
dish's Kit takes its ingredients from its station (Kitchen / Juice), and
the POS shows how many of each dish are left, or Sold out.

Stock model
-----------
* Raw materials reach the Kitchen only through Stores issues.
* A Cooking Entry consumes the recipe's ingredients from the Kitchen.
  Semi-finished items (batter, sambar, gravy) go back into the Kitchen
  as ingredients for other recipes; dishes go to **Ready Food**, which
  is what the restaurant sells from.
* Made-to-order dishes are not cooked ahead: their recipe is consumed
  when they are ordered.

Highlights
----------
* Kitchen item type on the product: Raw Material, Semi-finished, Dish
  (Batch Cooked or Made to Order).
* Recipes on the Bill of Materials with version, effective date,
  approval, standard yield, portion size, cook time, expected wastage.
* Day Close: leftovers counted at closing are carried forward, sent to
  the Ashram or written off; Leftover Report of cooked / sold / left.
* Touch-friendly Cooking Board and Cooking Entry for a kitchen tablet,
  with yield and consumption variance, cost per portion and meal session.
""",
    'author': 'Oskloud',
    'website': 'https://www.oskloud.com',
    'depends': [
        # Department locations, financial-year numbering.
        'santhigiri_stores',
        # Recipes (Bill of Materials) and the orders that consume them.
        'mrp',
        # Table orders; pos_mrp sells Kit recipes and costs them.
        'pos_restaurant',
        'pos_mrp',
        # Table QR ordering; QR orders go straight to the station displays.
        'pos_self_order',
        # Waiter PIN logins: tickets and alerts carry the waiter's name.
        'pos_hr',
        # Reasons for discounts, refunds and cancelled kitchen items (BRS 7.4).
        'santhigiri_pos',
        # Points scheme for restaurant customers.
        'pos_loyalty',
    ],
    'data': [
        # Security
        'security/kitchen_security.xml',
        'security/ir.model.access.csv',

        # Data
        'data/ir_sequence_data.xml',
        'data/kitchen_data.xml',

        # Views
        'views/product_views.xml',
        'views/mrp_bom_views.xml',
        'views/stock_location_views.xml',
        'views/kitchen_cooking_views.xml',
        'views/kitchen_ticket_views.xml',
        'views/kitchen_day_close_views.xml',
        'views/order_type_views.xml',

        # Reports
        'report/table_qr_report.xml',

        # Menus - always last
        'views/menus.xml',
        'views/wastage_report_views.xml',
        'views/recipe_import_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'santhigiri_kitchen/static/src/display/**/*',
        ],
        'point_of_sale._assets_pos': [
            'santhigiri_kitchen/static/src/pos/**/*',
        ],
        'pos_self_order.assets': [
            'santhigiri_kitchen/static/src/self_order/**/*',
        ],
        'pos_self_order.assets_tests': [
            'santhigiri_kitchen/static/tests/self_order_tours/**/*',
        ],
        'web.assets_tests': [
            'santhigiri_kitchen/static/tests/tours/**/*',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
