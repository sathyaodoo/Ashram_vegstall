# -*- coding: utf-8 -*-
"""Sample Bakery ingredients, items, recipes and opening stock.

Run inside an Odoo shell on the target database, after the Supermarket
samples (it reuses their GST taxes and counter):

    BAKERY_COMPANY="Santhigiri Restaurant & Total Mart" \\
    python3 odoo-bin shell -d <db> --addons-path=... \\
        < santhigiri_bakery/scripts/load_bakery_samples.py

* Ingredients are kitchen raw materials (batches with expiry dates) kept in
  the Bakery department; a few kilos also sit in the Main Store, for a
  requisition test.
* Bakery items are baked in batches with an expiry date and sold at the
  Supermarket counter (section "Bakery"), MRP with GST included.

Safe to run again: matched on reference; stock only added where none.
DRY_RUN=1 shows the result without saving it.
"""
import os
from datetime import timedelta

from odoo import fields
from odoo.addons.santhigiri_supermarket.models.product import ean13

COMPANY_NAME = os.environ.get('BAKERY_COMPANY', 'Santhigiri Restaurant & Total Mart')

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
if not company:
    raise SystemExit('Company %r not found' % COMPANY_NAME)
env = env(context=dict(env.context, allowed_company_ids=[company.id], tracking_disable=True))  # noqa: F821
bakery = company._bakery_setup()
setup = company._supermarket_setup()
config, section = setup['pos'], setup['section']
main_store = env['stock.location'].search([('is_main_store', '=', True), ('company_id', '=', company.id)], limit=1)
kg, unit = env.ref('uom.product_uom_kgm'), env.ref('uom.product_uom_unit')
Product = env['product.product']
Tax = env['account.tax'].with_context(active_test=False)
GST = {rate: Tax.search([('name', '=', '%s%% GST S (Incl.)' % rate), ('company_id', '=', company.id)], limit=1)
       for rate in (5, 12, 18)}
GST[0] = Tax

categ = env['product.category']
bakery_categ = categ.search([('name', '=', 'Bakery'), ('parent_id.name', '=', 'Supermarket')], limit=1) \
    or categ.create({'name': 'Bakery', 'parent_id': categ.search([('name', '=', 'Supermarket'), ('parent_id', '=', False)],
                                                               limit=1).id})
raw_categ = categ.search([('name', '=', 'Bakery Ingredients')], limit=1) or categ.create({
    'name': 'Bakery Ingredients',
    'parent_id': categ.search([('name', '=', 'Raw Materials')], limit=1).id,
    'removal_strategy_id': env.ref('product_expiry.removal_fefo').id,
})
pos_section = env['pos.category'].sudo().search([('name', '=', 'Bakery'), ('parent_id', '=', section.id)], limit=1) \
    or env['pos.category'].sudo().create({'name': 'Bakery', 'parent_id': section.id})
config.iface_available_categ_ids = [(4, pos_section.id)]


def find(ref):
    return Product.search([('default_code', '=', ref), ('company_id', 'in', [company.id, False])], limit=1)


#: ref, name, unit, cost, shelf life (days)
INGREDIENTS = [
    ('BK-R01', 'Maida', kg, 42, 180),
    ('BK-R02', 'Butter', kg, 520, 60),
    ('BK-R03', 'Baking Yeast', kg, 300, 120),
]
ingredients = {}
for ref, name, uom, cost, days in INGREDIENTS:
    product = find(ref) or Product.create({
        'name': name, 'default_code': ref, 'type': 'consu', 'is_storable': True, 'purchase_ok': True,
        'kitchen_item_type': 'raw', 'uom_id': uom.id, 'standard_price': cost, 'categ_id': raw_categ.id,
        'tracking': 'lot', 'use_expiration_date': True, 'expiration_time': days,
        'alert_time': 15, 'removal_time': 0, 'use_time': 0, 'company_id': company.id,
    })
    ingredients[ref] = product
for name in ('Sugar', 'Salt', 'Milk'):
    ingredients[name] = Product.search([('name', '=', name), ('kitchen_item_type', '=', 'raw')], limit=1)

#: ref, name, MRP, GST %, HSN, shelf life (days), batch yield, recipe [(ingredient, qty)]
ITEMS = [
    ('BK-001', 'Bread Loaf 400 g', 45, 0, '1905', 3, 20,
     [('BK-R01', 5.0), ('BK-R03', 0.1), ('Sugar', 0.3), ('Salt', 0.1), ('Milk', 1.0)]),
    ('BK-002', 'Veg Puff', 25, 18, '1905', 1, 40,
     [('BK-R01', 2.0), ('BK-R02', 0.8), ('Salt', 0.05)]),
    ('BK-003', 'Butter Cookies 200 g', 80, 18, '1905', 30, 25,
     [('BK-R01', 3.0), ('BK-R02', 1.5), ('Sugar', 1.5)]),
    ('BK-004', 'Plum Cake 500 g', 250, 18, '1905', 15, 10,
     [('BK-R01', 2.5), ('BK-R02', 1.0), ('Sugar', 1.5), ('Milk', 1.0)]),
]
items = {}
for ref, name, price, rate, hsn, days, yield_qty, recipe in ITEMS:
    product = find(ref)
    vals = {
        'name': name, 'default_code': ref, 'type': 'consu', 'is_storable': True, 'sale_ok': True,
        'available_in_pos': True, 'kitchen_item_type': 'bakery', 'uom_id': unit.id,
        'list_price': price, 'categ_id': bakery_categ.id, 'pos_categ_ids': [(6, 0, pos_section.ids)],
        'taxes_id': [(6, 0, GST[rate].ids)], 'company_id': company.id,
        'tracking': 'lot', 'use_expiration_date': True, 'expiration_time': days,
        'alert_time': max(days // 3, 1) if days > 1 else 0, 'removal_time': 0, 'use_time': 0,
        'barcode': ean13('20000000%04d' % (int(ref[3:]) + 100)),
    }
    if 'l10n_in_hsn_code' in Product._fields:
        vals['l10n_in_hsn_code'] = hsn
    if product:
        product.write({k: v for k, v in vals.items() if k not in ('tracking', 'use_expiration_date', 'barcode')})
    else:
        product = Product.create(vals)
    items[ref] = product
    if not env['mrp.bom'].search([('product_tmpl_id', '=', product.product_tmpl_id.id)], limit=1):
        bom = env['mrp.bom'].create({
            'product_tmpl_id': product.product_tmpl_id.id, 'product_qty': yield_qty, 'product_uom_id': unit.id,
            'consumption': 'flexible', 'company_id': company.id, 'expected_wastage': 5.0,
            'effective_date': fields.Date.context_today(company) - timedelta(days=1),
            'bom_line_ids': [fields.Command.create({
                'product_id': ingredients[ing].id, 'product_qty': qty, 'product_uom_id': ingredients[ing].uom_id.id,
            }) for ing, qty in recipe],
        })
        bom.action_recipe_approve()

# Opening ingredient stock in the Bakery (and some in the Main Store).
Quant = env['stock.quant'].sudo()
end_of_day = env['stock.move']._stores_end_of_day
today = fields.Date.context_today(company)
report = []


def add_stock(product, location, qty, lot_name):
    lot = env['stock.lot']
    if product.tracking == 'lot':
        lot = env['stock.lot'].search([('name', '=', lot_name), ('product_id', '=', product.id)], limit=1) \
            or env['stock.lot'].create({
                'name': lot_name, 'product_id': product.id, 'company_id': company.id,
                'expiration_date': end_of_day(today + timedelta(days=product.expiration_time)),
            })
    Quant.with_context(inventory_mode=True).create({
        'product_id': product.id, 'location_id': location.id, 'lot_id': lot.id, 'inventory_quantity': qty,
    }).with_context(inventory_name='Bakery opening stock').action_apply_inventory()
    report.append('%s: %g %s in %s' % (product.name, qty, product.uom_id.name, location.display_name))


for key, qty in (('BK-R01', 30), ('BK-R02', 8), ('BK-R03', 1), ('Sugar', 6), ('Salt', 2), ('Milk', 6)):
    product = ingredients[key]
    if product and not product.with_context(location=bakery.id).qty_available:
        add_stock(product, bakery, qty, 'BAKERY-OPENING')
if main_store and not ingredients['BK-R01'].with_context(location=main_store.id).qty_available:
    add_stock(ingredients['BK-R01'], main_store, 50, 'MAIN-OPENING')

print('BAKERY: department %s, %s items, counter section "%s"' % (bakery.display_name, len(items), pos_section.name))
for ref, product in items.items():
    bom = env['mrp.bom'].search([('product_tmpl_id', '=', product.product_tmpl_id.id)], limit=1)
    print('  %s %-22s Rs %6.2f  %s  shelf %s d  recipe: %g per batch (%s)' % (
        ref, product.name, product.list_price, product.barcode, product.expiration_time,
        bom.product_qty, bom.recipe_state))
for line in report:
    print('  ' + line)

if os.environ.get('DRY_RUN'):
    env.cr.rollback()
    print('DRY RUN: nothing saved')
else:
    env.cr.commit()
