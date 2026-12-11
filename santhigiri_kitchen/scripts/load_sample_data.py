# -*- coding: utf-8 -*-
"""Sample kitchen master data: items, recipes and opening Main Store stock.

Run inside an Odoo shell on the target database:

    KITCHEN_COMPANY="Santhigiri Restaurant & Total Mart" \\
    python3 odoo-bin shell -d <db> --addons-path=... \\
        < santhigiri_kitchen/scripts/load_sample_data.py

Safe to run again: items are matched on their Internal Reference, recipes on
their item, and opening stock is only added where the Main Store has none.
The client replaces this with their own list once the categories are final.

Tea and coffee are not sold by the restaurant: they get their own POS later.
"""
import os

from odoo import fields

COMPANY_NAME = os.environ.get('KITCHEN_COMPANY', 'Santhigiri Restaurant & Total Mart')

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
if not company:
    raise SystemExit('Company %r not found' % COMPANY_NAME)
env = env(context=dict(env.context, allowed_company_ids=[company.id], tracking_disable=True))  # noqa: F821
company._kitchen_setup()

uom = {
    'kg': env.ref('uom.product_uom_kgm'),
    'g': env.ref('uom.product_uom_gram'),
    'L': env.ref('uom.product_uom_litre'),
    'ml': env.ref('uom.product_uom_milliliter'),
    'unit': env.ref('uom.product_uom_unit'),
    'plate': env.ref('santhigiri_kitchen.uom_plate'),
    'glass': env.ref('santhigiri_kitchen.uom_glass'),
}


def category(path):
    parent = env['product.category']
    for name in path.split(' / '):
        categ = env['product.category'].search([('name', '=', name), ('parent_id', '=', parent.id)], limit=1)
        parent = categ or env['product.category'].create({'name': name, 'parent_id': parent.id})
    return parent


CATEG = {
    'grain': category('Kitchen / Raw Materials / Grains & Pulses'),
    'veg': category('Kitchen / Raw Materials / Vegetables & Fruits'),
    'dairy': category('Kitchen / Raw Materials / Dairy'),
    'spice': category('Kitchen / Raw Materials / Oils & Spices'),
    'bev': category('Kitchen / Raw Materials / Beverage Ingredients'),
    'semi': category('Kitchen / Semi-finished'),
    'meals': category('Food & Beverages / Restaurant / Meals'),
    'tiffin': category('Food & Beverages / Restaurant / Tiffin'),
    'drinks': category('Food & Beverages / Restaurant / Beverages'),
}

# Weighted average cost (BRS 9.3): a cooked batch is valued at what its
# ingredients cost, and semi-finished items carry that cost into the dishes.
for categ in CATEG.values():
    categ.with_company(company).property_cost_method = 'average'

# code, name, category, unit, cost, opening Main Store stock
RAW = [
    ('RM-001', 'Raw Rice', 'grain', 'kg', 60, 100),
    ('RM-002', 'Idli Rice', 'grain', 'kg', 55, 50),
    ('RM-003', 'Urad Dal', 'grain', 'kg', 130, 25),
    ('RM-004', 'Toor Dal', 'grain', 'kg', 140, 25),
    ('RM-005', 'Onion', 'veg', 'kg', 40, 30),
    ('RM-006', 'Tomato', 'veg', 'kg', 35, 20),
    ('RM-007', 'Potato', 'veg', 'kg', 30, 30),
    ('RM-008', 'Drumstick', 'veg', 'kg', 60, 10),
    ('RM-009', 'Coconut', 'veg', 'unit', 30, 60),
    ('RM-010', 'Orange', 'veg', 'kg', 80, 20),
    ('RM-011', 'Coconut Oil', 'spice', 'L', 220, 15),
    ('RM-012', 'Sambar Powder', 'spice', 'kg', 300, 5),
    ('RM-013', 'Mustard Seeds', 'spice', 'kg', 120, 3),
    ('RM-014', 'Salt', 'spice', 'kg', 20, 10),
    ('RM-015', 'Milk', 'dairy', 'L', 56, 40),
    ('RM-016', 'Curd', 'dairy', 'kg', 70, 15),
    ('RM-018', 'Sugar', 'bev', 'kg', 45, 20),
]

# code, name, unit, shelf life (h), storage
SEMI = [
    ('SF-001', 'Dosa Batter', 'kg', 24, 'chilled'),
    ('SF-002', 'Sambar', 'L', 8, 'hot'),
    ('SF-003', 'Coconut Chutney', 'kg', 6, 'chilled'),
    ('SF-004', 'Potato Masala', 'kg', 8, 'hot'),
]

# code, name, category, unit, preparation, station, price, shelf life (h)
DISHES = [
    ('DSH-001', 'Veg Meals', 'meals', 'plate', 'batch', 'kitchen', 120, 4),
    ('DSH-002', 'Sambar Rice', 'meals', 'plate', 'batch', 'kitchen', 80, 4),
    ('DSH-003', 'Masala Dosa', 'tiffin', 'plate', 'to_order', 'kitchen', 70, 1),
    ('DSH-004', 'Plain Dosa', 'tiffin', 'plate', 'to_order', 'kitchen', 50, 1),
    ('DSH-006', 'Fresh Orange Juice', 'drinks', 'glass', 'to_order', 'juice', 60, 1),
]

# item code: (yield, unit, portion, cook time, wastage %, [(ingredient code, qty, unit)])
RECIPES = {
    'SF-001': (10, 'kg', '', 30, 3, [('RM-002', 6, 'kg'), ('RM-003', 2, 'kg'), ('RM-014', 100, 'g')]),
    'SF-002': (10, 'L', '1 ladle - 100 ml', 45, 5, [
        ('RM-004', 1, 'kg'), ('RM-008', 500, 'g'), ('RM-006', 500, 'g'), ('RM-005', 500, 'g'),
        ('RM-012', 150, 'g'), ('RM-011', 100, 'ml'), ('RM-013', 20, 'g'), ('RM-014', 100, 'g'),
    ]),
    'SF-003': (2, 'kg', '50 g', 15, 5, [('RM-009', 6, 'unit'), ('RM-011', 50, 'ml'), ('RM-013', 10, 'g'), ('RM-014', 30, 'g')]),
    'SF-004': (5, 'kg', '100 g', 30, 5, [('RM-007', 4, 'kg'), ('RM-005', 1, 'kg'), ('RM-011', 100, 'ml'), ('RM-013', 20, 'g'), ('RM-014', 50, 'g')]),
    'DSH-001': (40, 'plate', '1 plate - rice 300 g, sambar 150 ml, curd 50 g', 60, 5, [
        ('RM-001', 6, 'kg'), ('SF-002', 6, 'L'), ('RM-016', 2, 'kg'),
    ]),
    'DSH-002': (40, 'plate', '1 plate - 350 g', 45, 5, [('RM-001', 4, 'kg'), ('SF-002', 6, 'L')]),
    'DSH-003': (1, 'plate', '1 dosa with masala, chutney, sambar', 5, 0, [
        ('SF-001', 150, 'g'), ('SF-004', 100, 'g'), ('SF-003', 50, 'g'), ('SF-002', 100, 'ml'),
    ]),
    'DSH-004': (1, 'plate', '1 dosa with chutney, sambar', 4, 0, [
        ('SF-001', 150, 'g'), ('SF-003', 50, 'g'), ('SF-002', 100, 'ml'),
    ]),
    'DSH-006': (1, 'glass', '250 ml', 4, 0, [('RM-010', 400, 'g'), ('RM-018', 20, 'g')]),
}

# Restaurant POS menu sections, by sample category.
POS_SECTION = {'meals': 'Meals', 'tiffin': 'Tiffin', 'drinks': 'Juice'}
pos_categ = {}
for key, name in POS_SECTION.items():
    pos_categ[key] = env['pos.category'].search([('name', '=', name)], limit=1) or env['pos.category'].create({'name': name})

Product = env['product.product']


def upsert(code, vals):
    product = Product.search([('default_code', '=', code), ('company_id', 'in', [company.id, False])], limit=1)
    # Stock tracking and the recipe type follow the item's preparation
    # (see product.template._kitchen_sync_stock_settings).
    vals = dict(vals, default_code=code, company_id=company.id, type='consu')
    if product:
        product.write(vals)
    else:
        product = Product.create(vals)
    return product


items = {}
for code, name, categ, unit, cost, _opening in RAW:
    items[code] = upsert(code, {
        'name': name, 'categ_id': CATEG[categ].id, 'uom_id': uom[unit].id,
        'standard_price': cost, 'kitchen_item_type': 'raw', 'purchase_ok': True, 'sale_ok': False,
    })
for code, name, unit, shelf, storage in SEMI:
    items[code] = upsert(code, {
        'name': name, 'categ_id': CATEG['semi'].id, 'uom_id': uom[unit].id,
        'kitchen_item_type': 'semi', 'kitchen_shelf_life': shelf, 'kitchen_storage': storage,
        'purchase_ok': False, 'sale_ok': False,
    })
for code, name, categ, unit, prep, station, price, shelf in DISHES:
    items[code] = upsert(code, {
        'name': name, 'categ_id': CATEG[categ].id, 'uom_id': uom[unit].id,
        'kitchen_item_type': 'dish', 'dish_preparation': prep, 'kitchen_station': station,
        'list_price': price, 'kitchen_shelf_life': shelf, 'kitchen_storage': 'hot',
        'purchase_ok': False, 'sale_ok': True,
        'available_in_pos': True, 'pos_categ_ids': [fields.Command.set(pos_categ[categ].ids)],
    })

Bom = env['mrp.bom']
for code, (yield_qty, unit, portion, cook_time, wastage, lines) in RECIPES.items():
    product = items[code]
    if Bom.search_count([('product_tmpl_id', '=', product.product_tmpl_id.id)]):
        continue
    recipe = Bom.create({
        'product_tmpl_id': product.product_tmpl_id.id,
        'product_qty': yield_qty,
        'product_uom_id': uom[unit].id,
        'consumption': 'flexible',
        'company_id': company.id,
        'portion_size': portion,
        'cook_time': cook_time,
        'expected_wastage': wastage,
        'effective_date': fields.Date.context_today(Bom),
        'bom_line_ids': [
            fields.Command.create({'product_id': items[c].id, 'product_qty': q, 'product_uom_id': uom[u].id})
            for c, q, u in lines
        ],
    })
    recipe.action_recipe_approve()

# Opening stock in the Main Store, so Requisition -> Issue -> Cook can be shown.
main_store = env['stock.location']._get_main_store()
for code, _name, _categ, _unit, _cost, opening in RAW:
    product = items[code]
    if product.with_context(location=main_store.id).qty_available:
        continue
    env['stock.quant'].with_context(inventory_mode=True).create({
        'product_id': product.id,
        'location_id': main_store.id,
        'inventory_quantity': opening,
    }).action_apply_inventory()

# Restaurant POS: menu sections and payment methods. _kitchen_setup has
# already pointed it at Ready Food.
bank = env['account.journal'].search([('type', '=', 'bank'), ('company_id', '=', company.id)], limit=1)
for config in env['pos.config'].search([('company_id', '=', company.id), ('is_kitchen_pos', '=', True)]):
    values = {
        'limit_categories': True,
        'iface_available_categ_ids': [fields.Command.set([c.id for c in pos_categ.values()])],
    }
    session_open = config.session_ids.filtered(lambda ses: ses.state != 'closed')
    if session_open:
        print('POS %s has an open session: close it and run again to add UPI.' % config.name)
    elif bank and not config.payment_method_ids.filtered(lambda m: m.name == 'UPI'):
        upi = env['pos.payment.method'].search([('name', '=', 'UPI'), ('company_id', '=', company.id)], limit=1) \
            or env['pos.payment.method'].create({'name': 'UPI', 'journal_id': bank.id, 'company_id': company.id})
        values['payment_method_ids'] = [fields.Command.link(upi.id)]
    config.write(values)

env.cr.commit()
print('KITCHEN SAMPLE DATA: %s raw, %s semi-finished, %s dishes, %s recipes in %s' % (
    len(RAW), len(SEMI), len(DISHES),
    Bom.search_count([('is_kitchen_recipe', '=', True), ('company_id', '=', company.id)]),
    company.name,
))
