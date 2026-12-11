# -*- coding: utf-8 -*-
"""Expiry dates on kitchen raw materials: batches (lots) with an expiry date.

Run inside an Odoo shell on the target database:

    KITCHEN_COMPANY="Santhigiri Restaurant & Total Mart" \\
    python3 odoo-bin shell -d <db> --addons-path=... \\
        < santhigiri_kitchen/scripts/setup_raw_material_expiry.py

* Every raw material is tracked by batch with an expiry date: the receipt
  line's Expiry Date proposes receipt date + shelf life, the Store Keeper
  types the date on the pack instead where it differs. A batch without a
  number takes the receipt's number. Batches expire at the end of the day.
* Oldest expiry first (FEFO) for the raw material categories, so issues and
  cooking use the batch that expires first; expired batches are never
  issued, cooked or counted on the POS.
* Stock already on hand becomes an OPENING batch per item, dated today +
  shelf life. Correct those dates under Inventory > Lots/Serial Numbers
  where the packs say otherwise.

Shelf lives below are sample values (days) for the client to confirm; the
alert is raised that many days before expiry. Safe to run again: items
already tracked keep their settings and stock. DRY_RUN=1 shows the result
without saving it.
"""
import os
from datetime import timedelta

from odoo import fields

COMPANY_NAME = os.environ.get('KITCHEN_COMPANY', 'Santhigiri Restaurant & Total Mart')

#: item: (shelf life, alert before expiry), in days.
SHELF_LIFE = {
    'Milk': (2, 1),
    'Curd': (3, 1),
    'Drumstick': (5, 1),
    'Tomato': (7, 2),
    'Orange': (10, 2),
    'Onion': (20, 3),
    'Coconut': (30, 5),
    'Potato': (30, 5),
    'Coconut Oil': (180, 30),
    'Sambar Powder': (180, 30),
    'Toor Dal': (270, 30),
    'Urad Dal': (270, 30),
    'Raw Rice': (365, 30),
    'Idli Rice': (365, 30),
    'Mustard Seeds': (365, 30),
    'Sugar': (365, 30),
    'Tea Powder': (365, 30),
    'Salt': (730, 30),
}
DEFAULT_SHELF_LIFE = (30, 5)

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
if not company:
    raise SystemExit('Company %r not found' % COMPANY_NAME)
env = env(context=dict(env.context, allowed_company_ids=[company.id], tracking_disable=True))  # noqa: F821

raw = env['product.product'].search([
    ('kitchen_item_type', '=', 'raw'),
    ('company_id', 'in', [company.id, False]),
])
fefo = env.ref('product_expiry.removal_fefo')
categories = raw.categ_id
categories |= categories.parent_id.filtered(lambda c: c.name == 'Raw Materials')
categories.write({'removal_strategy_id': fefo.id})

Quant = env['stock.quant'].sudo()
report = []
for product in raw:
    days, alert = SHELF_LIFE.get(product.name, DEFAULT_SHELF_LIFE)
    if product.tracking == 'none':
        product.write({
            'tracking': 'lot', 'use_expiration_date': True,
            'expiration_time': days, 'alert_time': alert, 'removal_time': 0, 'use_time': 0,
        })
    # Stock received before batches were tracked: one OPENING batch.
    loose = Quant.search([
        ('product_id', '=', product.id), ('lot_id', '=', False),
        ('location_id.usage', '=', 'internal'), ('company_id', '=', company.id),
        ('quantity', '>', 0),
    ])
    if loose:
        total = sum(loose.mapped('quantity'))
        lot = env['stock.lot'].search([
            ('name', '=', 'OPENING'), ('product_id', '=', product.id), ('company_id', '=', company.id),
        ], limit=1) or env['stock.lot'].create({
            'name': 'OPENING', 'product_id': product.id, 'company_id': company.id,
            'expiration_date': env['stock.move']._stores_end_of_day(
                fields.Date.context_today(product) + timedelta(days=product.expiration_time)),
        })
        adjust = Quant
        for quant in loose:
            qty = quant.quantity
            quant.with_context(inventory_mode=True).inventory_quantity = 0
            adjust |= quant
            adjust |= Quant.with_context(inventory_mode=True).create({
                'product_id': product.id, 'location_id': quant.location_id.id,
                'lot_id': lot.id, 'inventory_quantity': qty,
            })
        adjust.with_context(inventory_name='Opening batch (expiry tracking)').action_apply_inventory()
        report.append('%s: %g %s -> batch OPENING, expires %s' % (
            product.name, total, product.uom_id.name, lot.expiration_date.date()))
    else:
        report.append('%s: no stock' % product.name)

if os.environ.get('DRY_RUN'):
    env.cr.rollback()
    print('DRY RUN: nothing saved')
else:
    env.cr.commit()
print('RAW MATERIAL EXPIRY: %s items, FEFO on %s' % (len(raw), ', '.join(categories.mapped('complete_name'))))
for line in report:
    print('  ' + line)
