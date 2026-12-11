# -*- coding: utf-8 -*-
"""Import the Tally product master (Product_Master_Raw_and_Finished.xlsx).

Run inside an Odoo shell on the target database:

    PRODUCT_MASTER=~/Documents/santhigiri/Product_Master_Raw_and_Finished.xlsx \\
    MASTER_COMPANY="Santhigiri Restaurant & Total Mart" \\
    python3 odoo-bin shell -d <db> --addons-path=... \\
        < santhigiri_masters/scripts/import_product_master.py

Reads the "All Items (Tally details)" sheet:

* Categories "Raw Materials / ..." and "Finished Products / ..." (Average cost).
* Raw materials: stocked, purchase GST only; kitchen ingredients are marked
  as Kitchen raw materials.
* Made in-house (Prepared Food, Juices): Made-to-Order dishes, not stocked,
  sales GST only, on the Restaurant counter (juices on the Juice Counter).
* Bought for resale: stocked, sales and purchase GST. Bakery, Ice Creams,
  Soft Drinks and Other Resale sell at the Supermarket counter; Ice Creams
  and Soft Drinks also at the Restaurant; Food Court items at the Restaurant.
* Tally's retail rates are without GST, but what the customer pays is the
  round price with GST (Rs 19.05 + 5% = Rs 20). Selling prices are stored
  with GST included, on the "X% GST S (Incl.)" taxes (as the Restaurant
  already uses), so counter totals come out round and invoices still show
  CGST / SGST. Dishes made in-house get the restaurant SAC 996331. MRP is
  kept only where the price with GST does not exceed it.
* Opening stock at Tally's opening rate: raw materials into the Main Store,
  resale items into the Supermarket shelf, Food Court items into the
  Restaurant's Ready Food.

Items are matched on the Tally code (else the name), so running it again
updates instead of duplicating; opening stock is only loaded for items that
have none yet. DRY_RUN=1 rolls everything back. Everything the file could not give cleanly is written to an
issues workbook next to the master.
"""
import os
import re

import openpyxl

from odoo import Command

PATH = os.path.expanduser(os.environ.get(
    'PRODUCT_MASTER', '~/Documents/santhigiri/Product_Master_Raw_and_Finished.xlsx'))
COMPANY_NAME = os.environ.get('MASTER_COMPANY', 'Santhigiri Restaurant & Total Mart')
SHEET = 'All Items (Tally details)'

#: Restaurant menu sections and Supermarket sections per finished category.
RESTAURANT_SECTIONS = {
    'Prepared Food': 'Prepared Food',
    'Juices (Happy Sips)': 'Juices',
    'Food Court Items': 'Food Court',
    'Soft Drinks & Beverages': 'Soft Drinks & Beverages',
    'Ice Creams': 'Ice Creams',
}
SUPERMARKET_SECTIONS = {
    'Bakery': 'Bakery',
    'Ice Creams': 'Ice Creams',
    'Soft Drinks & Beverages': 'Soft Drinks & Beverages',
    'Other Resale Items': 'Other Resale',
}
#: Raw material groups that are not kitchen ingredients.
NOT_KITCHEN = {'Packing Materials', 'Soap'}
#: Restaurant service: what the in-house dishes are billed under.
SAC_RESTAURANT = '996331'
#: Old sample sections no longer used.
OLD_SECTIONS = ['Meals', 'Tiffin', 'Packaged Foods', 'Personal Care', 'Pooja Items', 'Ayurveda']

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
if not company:
    raise SystemExit('Company %r not found' % COMPANY_NAME)
env = env(context=dict(env.context, allowed_company_ids=[company.id], tracking_disable=True,  # noqa: F821
                       mail_create_nolog=True))
Product = env['product.template'].with_company(company)
Category = env['product.category'].with_company(company)
PosCategory = env['pos.category']
Tax = env['account.tax'].with_context(active_test=False)

issues = []


def issue(name, problem, detail=''):
    issues.append((name, problem, detail))


def clean(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip()


# ----------------------------------------------------------------------
# Read the sheet
# ----------------------------------------------------------------------
workbook = openpyxl.load_workbook(PATH, data_only=True)
rows = list(workbook[SHEET].iter_rows(values_only=True))
header = rows[0]
items = [dict(zip(header, row)) for row in rows[1:] if row and row[0]]
print('Read %d items from %s' % (len(items), PATH))

# ----------------------------------------------------------------------
# Units, taxes, categories, sections, locations
# ----------------------------------------------------------------------
UNITS = {
    'Units': env.ref('uom.product_uom_unit'),
    'kg': env.ref('uom.product_uom_kgm'),
    'L': env.ref('uom.product_uom_litre'),
}


def gst(rate, use):
    """The company's GST tax that adds `rate` % on top of the price."""
    if rate in (None, ''):
        return Tax
    rate = float(rate)
    if not rate:
        return Tax
    tax = Tax.search([
        ('company_id', '=', company.id), ('type_tax_use', '=', use), ('amount_type', '=', 'group'),
        ('amount', '=', rate), ('name', '=', '%g%% GST %s' % (rate, 'S' if use == 'sale' else 'P')),
    ], limit=1)
    # The GST group adds CGST + SGST: both halves must be active too.
    (tax | tax.children_tax_ids).filtered(lambda t: not t.active).write({'active': True})
    return tax


def gst_included(rate):
    """The sale GST with the tax inside the price, made from the chart's
    GST group the first time (as setup_restaurant_gst.py does)."""
    if not rate:
        return Tax
    rate = float(rate)
    name = '%g%% GST S (Incl.)' % rate
    tax = Tax.search([('name', '=', name), ('company_id', '=', company.id)], limit=1)
    if not tax:
        source = gst(rate, 'sale')
        if not source:
            return Tax
        children = Tax
        for child in source.children_tax_ids:
            child_name = '%s (Incl.)' % child.name
            children |= Tax.search([('name', '=', child_name), ('company_id', '=', company.id)], limit=1) \
                or child.copy({'name': child_name, 'price_include_override': 'tax_included'})
        tax = source.copy({'name': name, 'description': 'GST %g%% (incl.)' % rate})
        tax.write({'price_include_override': 'tax_included', 'children_tax_ids': [Command.set(children.ids)]})
    (tax | tax.children_tax_ids).filtered(lambda t: not t.active).write({'active': True})
    return tax


def category(path):
    parent = Category.browse()
    for name in path.split(' / '):
        found = Category.search([('name', '=', name), ('parent_id', '=', parent.id)], limit=1)
        if not found:
            found = Category.create({'name': name, 'parent_id': parent.id})
        parent = found
    if parent.property_cost_method != 'average':
        parent.property_cost_method = 'average'
    return parent


supermarket_root = company._supermarket_pos_category()
restaurant_pos = env['pos.config'].search([('company_id', '=', company.id), ('is_kitchen_pos', '=', True)], limit=1)
supermarket_pos = company._supermarket_pos()


def section(name, parent=None):
    parent = parent or PosCategory.browse()
    found = PosCategory.search([('name', '=', name), ('parent_id', '=', parent.id)], limit=1)
    return found or PosCategory.create({'name': name, 'parent_id': parent.id})


restaurant_sections = {key: section(name) for key, name in RESTAURANT_SECTIONS.items()}
supermarket_sections = {key: section(name, supermarket_root) for key, name in SUPERMARKET_SECTIONS.items()}
# "Juice" was the sample Restaurant section; the file's juices use "Juices".
if restaurant_pos:
    restaurant_pos.write({'iface_available_categ_ids': [Command.link(s.id) for s in restaurant_sections.values()]})
if supermarket_pos and supermarket_pos.limit_categories:
    supermarket_pos.write({'iface_available_categ_ids': [Command.link(s.id) for s in supermarket_sections.values()]})

main_store = env['stock.location'].with_company(company)._get_main_store()
supermarket_shelf = company._supermarket_warehouse().lot_stock_id
ready_food = company._kitchen_ready_location()

# ----------------------------------------------------------------------
# Items
# ----------------------------------------------------------------------
created = updated = 0
opening = []      # (template, location, qty, rate)
for row in items:
    name = clean(row['Name'])
    code = clean(row['Internal Reference (Tally code)']) or False
    group = row['Product Category'].split(' / ', 1)[1]
    raw = row['Classification'] == 'Raw Material'
    in_house = row['Made in-house?'] == 'Yes'
    unit = UNITS[row['Unit (new software)']]
    rate = row['GST Rate (%)']
    sale_tax = Tax if raw else gst_included(rate)
    purchase_tax = Tax if in_house else gst(rate, 'purchase')
    if rate is None:
        issue(name, 'No GST rate in Tally', 'Item imported without GST; set the tax.')
    elif rate and not (sale_tax or purchase_tax):
        issue(name, 'GST %s%% tax not found' % rate)
    if row['Cess (%)']:
        issue(name, 'Cess %s%% not applied' % row['Cess (%)'],
              'Only GST %s%% set; add the cess tax in the accounting step.' % rate)

    barcodes = [b.strip() for b in str(row['Barcode(s)'] or '').replace(';', ',').split(',') if b.strip()]
    if len(barcodes) > 1:
        issue(name, 'More than one barcode', 'Used %s; also %s' % (barcodes[0], ', '.join(barcodes[1:])))

    vals = {
        'name': name,
        'default_code': code,
        'type': 'consu',
        'is_storable': not in_house,
        'categ_id': category(row['Product Category']).id,
        'uom_id': unit.id,
        'list_price': round(float(row['Retail Sale Rate (excl. GST)'] or 0.0) * (1 + float(rate or 0) / 100), 2),
        'taxes_id': [Command.set(sale_tax.ids)],
        'supplier_taxes_id': [Command.set(purchase_tax.ids)],
        'l10n_in_hsn_code': SAC_RESTAURANT if in_house else (clean(row['HSN/SAC']) or False),
        'sale_ok': not raw,
        'purchase_ok': not in_house,
        'company_id': company.id,
    }
    if barcodes:
        vals['barcode'] = barcodes[0]
    if row['Opening Rate']:
        vals['standard_price'] = float(row['Opening Rate'])
    if raw:
        vals['available_in_pos'] = False
        if group not in NOT_KITCHEN:
            vals['kitchen_item_type'] = 'raw'
    else:
        sections = PosCategory.browse()
        if group in RESTAURANT_SECTIONS:
            sections |= restaurant_sections[group]
        if group in SUPERMARKET_SECTIONS:
            sections |= supermarket_sections[group]
        vals['available_in_pos'] = True
        vals['pos_categ_ids'] = [Command.set(sections.ids)]
        if in_house:
            vals.update({
                'kitchen_item_type': 'dish', 'dish_preparation': 'to_order',
                'kitchen_station': 'juice' if group.startswith('Juices') else 'kitchen',
            })
    if not row['Retail Sale Rate (excl. GST)'] and not raw:
        issue(name, 'No selling rate in Tally', 'Imported at Rs 0; set the rate before selling.')

    domain = [('company_id', '=', company.id)]
    template = Product.with_context(active_test=False).search(
        domain + ([('default_code', '=', code)] if code else [('name', '=', name)]), limit=1)
    if template:
        template.write(vals)
        updated += 1
    else:
        template = Product.create(vals)
        created += 1

    # MRP: only where the price with GST stays within it.
    mrp = row['MRP']
    if mrp:
        try:
            with env.cr.savepoint():
                template.supermarket_mrp = float(mrp)
        except Exception as error:  # noqa: BLE001 - reported, not fatal
            issue(name, 'Price with GST above MRP', '%s (MRP not set)' % getattr(error, 'args', [error])[0])

    qty = row['Opening Qty']
    if qty and not in_house:
        if raw:
            location = main_store
        elif group == 'Food Court Items':
            location = ready_food
        else:
            location = supermarket_shelf
        opening.append((template, location, float(qty), float(row['Opening Rate'] or 0.0)))

print('Items: %d created, %d updated' % (created, updated))

# ----------------------------------------------------------------------
# Opening stock
# ----------------------------------------------------------------------
Quant = env['stock.quant'].with_company(company)
loaded = Quant.browse()
value = 0.0
for template, location, qty, rate in opening:
    product = template.product_variant_id
    if Quant.search_count([('product_id', '=', product.id), ('location_id.usage', '=', 'internal')]):
        continue
    if rate:
        product.standard_price = rate
    quant = Quant.with_context(inventory_mode=True).create({
        'product_id': product.id, 'location_id': location.id, 'inventory_quantity': qty,
    })
    loaded |= quant
    value += qty * rate
if loaded:
    loaded.with_context(inventory_name='Opening stock (Tally)').action_apply_inventory()
print('Opening stock: %d items, Rs %.2f' % (len(loaded), value))

# ----------------------------------------------------------------------
# Old sample sections and categories
# ----------------------------------------------------------------------
for name in OLD_SECTIONS:
    for old in PosCategory.search([('name', '=', name)]):
        if not env['product.template'].with_context(active_test=False).search_count([('pos_categ_ids', 'in', old.ids)]):
            old.unlink()
for root in ('Kitchen', 'Supermarket', 'Food & Beverages', 'Food'):
    for old in Category.search([('complete_name', '=like', root + '%')], order='parent_path desc'):
        if not env['product.template'].with_context(active_test=False).search_count([('categ_id', '=', old.id)]) \
                and not old.child_id:
            old.unlink()

# ----------------------------------------------------------------------
# Issues workbook
# ----------------------------------------------------------------------
report = os.path.join(os.path.dirname(PATH), 'Product_Import_Issues.xlsx')
book = openpyxl.Workbook()
sheet = book.active
sheet.title = 'Issues'
sheet.append(['Item', 'Issue', 'Detail'])
for line in issues:
    sheet.append(list(line))
book.save(report)
if os.environ.get('DRY_RUN'):
    env.cr.rollback()
    print('DRY RUN: rolled back')
else:
    env.cr.commit()
print('Issues: %d, written to %s' % (len(issues), report))
