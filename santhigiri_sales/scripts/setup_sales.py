# -*- coding: utf-8 -*-
"""Switch on what BRS section 6 needs in Sales (run once per database).

    python3 odoo-bin shell -d <db> --addons-path=... < santhigiri_sales/scripts/setup_sales.py

* Discounts on Sales Order lines (Disc.% column) - checked against the
  discount limit (Sales > Configuration > Settings, 10% by default).
* Price lists - customer-specific rates, rates per customer type
  (price list "For Customer Type") and bulk pricing (minimum quantity
  rules). Turning them on gives each company a default price list with no
  rules, so prices stay as they are until rules are added.

Safe to run again.
"""
settings = env['res.config.settings'].create({})  # noqa: F821
settings.group_discount_per_so_line = True
settings.group_product_pricelist = True
settings.execute()
env.cr.commit()  # noqa: F821
print('Sales: line discounts and price lists are on.')
