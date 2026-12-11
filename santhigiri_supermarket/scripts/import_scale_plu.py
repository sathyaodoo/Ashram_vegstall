# -*- coding: utf-8 -*-
"""Import Total Mart's items from the scale price file.

The old POS software's Price List (Adv.) > Upload writes a text file
(plu_YYYYMMDD HHMMSS.txt) that the JHMA software loads into the weighing
scales. It holds every Total Mart item, one per line:

    PLU, item code, barcode, name, rate (with GST), 1 = by weight / 2 = by piece, 30, 2, GST x 100

This script brings those items into Odoo (company Santhigiri Restaurant &
Total Mart), on sale at the Supermarket counter:

* an item already in Odoo under the same barcode, or under the same name
  when it is one of the Tally vegetables or has no rate, gets its PLU and is put on the counter;
  its rate is taken from the file only when Odoo has none, and its unit
  and taxes are left alone (differences are listed);
* any other line becomes a new item: kg when sold by weight, Units by
  piece, rate with GST included (GST S (Incl.) taxes), the barcode from the
  file for packed goods, category Total Mart / Loose (by Weight) or
  Packed Goods, counter section of the same name.

Dry run unless COMMIT=1. Safe to rerun (matches by PLU first).

    SCALE_FILE="/path/plu_20261105 101658.txt" [COMMIT=1] \\
        odoo-bin shell -d <db> < santhigiri_supermarket/scripts/import_scale_plu.py
"""
import csv
import os
from collections import Counter, defaultdict

from odoo.addons.santhigiri_supermarket.models.product import scale_code

COMPANY_NAME = 'Santhigiri Restaurant & Total Mart'
PATH = os.environ.get('SCALE_FILE')
COMMIT = os.environ.get('COMMIT') == '1'
assert PATH and os.path.exists(PATH), 'Set SCALE_FILE to the scale price file'

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
assert company, 'Company %s not found' % COMPANY_NAME
env = env(context=dict(env.context, allowed_company_ids=[company.id], tracking_disable=True))  # noqa: F821
Template = env['product.template']
Product = env['product.product'].with_context(active_test=False)
nomenclature = company.nomenclature_id
kg, unit = env.ref('uom.product_uom_kgm'), env.ref('uom.product_uom_unit')


def norm(name):
    return ' '.join((name or '').upper().split())


# -- Taxes: rates in the file include GST ---------------------------------
taxes = {}
for pct in (5, 12, 18, 28, 40):
    tax = env['account.tax'].search([('company_id', '=', company.id), ('type_tax_use', '=', 'sale'),
                                     ('name', '=', '%s%% GST S (Incl.)' % pct)], limit=1)
    assert tax, 'Tax %s%% GST S (Incl.) missing' % pct
    taxes[pct] = tax

# -- Categories and counter sections ---------------------------------------
Category = env['product.category']
model_categ = Category.search([('complete_name', '=', 'Finished Products / Other Resale Items')], limit=1)
parent = Category.search([('name', '=', 'Total Mart'), ('parent_id', '=', False)], limit=1) \
    or Category.create({'name': 'Total Mart'})
categ = {}
for kind, name in (('1', 'Loose (by Weight)'), ('2', 'Packed Goods')):
    categ[kind] = Category.search([('name', '=', name), ('parent_id', '=', parent.id)], limit=1) \
        or Category.create({'name': name, 'parent_id': parent.id})
for record in (parent, *categ.values()):
    if model_categ:
        record.with_company(company).write({
            'property_cost_method': model_categ.with_company(company).property_cost_method,
            'property_valuation': model_categ.with_company(company).property_valuation,
        })

PosCategory = env['pos.category']
root = PosCategory.search([('name', '=', 'Supermarket'), ('parent_id', '=', False)], limit=1)
assert root, 'Supermarket section missing: run Set Up Supermarket first'
veg_section = PosCategory.search([('name', '=', 'Fruits & Vegetables'), ('parent_id', '=', root.id)], limit=1)
section = {}
for kind, name in (('1', 'Loose (by Weight)'), ('2', 'Packed Goods')):
    section[kind] = PosCategory.search([('name', '=', name), ('parent_id', '=', root.id)], limit=1) \
        or PosCategory.create({'name': name, 'parent_id': root.id})
counter = env['pos.config'].search([('company_id', '=', company.id), ('name', '=', 'Supermarket')], limit=1)
if counter.limit_categories:
    counter.iface_available_categ_ids |= section['1'] | section['2']

# -- Items already in Odoo -------------------------------------------------
existing = Template.search([('company_id', 'in', [company.id, False])])
by_plu = {t.supermarket_plu: t for t in existing if t.supermarket_plu}
by_name = defaultdict(lambda: Template)
for t in existing:
    by_name[norm(t.name)] |= t

report = defaultdict(list)
stats = Counter()

with open(PATH, newline='', encoding='ascii', errors='replace') as handle:
    rows = [r for r in csv.reader(handle) if len(r) >= 9 and r[0].strip().isdigit()]

for row in rows:
    plu, _code2, code, name, price, kind, _f7, _f8, gst = (c.strip() for c in row[:9])
    plu, name, price, gst = scale_code(plu), ' '.join(name.split()), float(price or 0), int(gst or 0) // 100
    weighed = kind == '1'
    owner = Product
    # Column 3 is the item's barcode in the old software: a real one, or the
    # PLU number itself for items it labelled in-store. Items sold by weight
    # are found by their scale label instead.
    barcode = '' if weighed else code
    item_taxes = taxes.get(gst) if gst else env['account.tax']
    if gst and not item_taxes:
        report['GST rate not found, item imported without GST'].append('%s %s (%s%%)' % (plu, name, gst))
        item_taxes = env['account.tax']

    # The barcode must not be read as something else at the counter, nor be another item's.
    if barcode:
        parsed = nomenclature.parse_barcode(barcode)
        kind_read = parsed['type'] if isinstance(parsed, dict) else 'gs1'
        owner = Product.search([('barcode', '=', barcode)], limit=1)
        if kind_read not in ('product', 'lot'):
            report['Barcode read as %s at the counter, not set' % kind_read].append('%s %s: %s' % (plu, name, barcode))
            barcode = ''

    template = by_plu.get(plu)
    if not template and barcode and owner:
        template = owner.product_tmpl_id
        owner = Product
    if not template:
        named = by_name.get(norm(name), Template)
        if len(named) > 1:
            report['Same name more than once in Odoo: new item created'].append('%s %s' % (plu, name))
        elif named and not named.supermarket_plu:
            # Same name: the same item only for the Tally vegetables or an
            # item without a rate; a priced Restaurant / Food Court item of
            # that name (CHAPATHI Rs 15 vs Rs 10 at Total Mart) is another one.
            if named.categ_id.complete_name == 'Raw Materials / Vegetables' or not named.list_price:
                template = named
            else:
                report['Same name as a Restaurant item: separate Total Mart item'].append(
                    '%s %s: Restaurant %.2f, Total Mart %.2f' % (plu, name, named.list_price, price))

    if template:
        stats['matched'] += 1
        vals = {'sale_ok': True, 'available_in_pos': True}
        if template.supermarket_plu != plu:
            if plu in by_plu:
                report['PLU already used by another item, not set'].append('%s %s' % (plu, name))
            else:
                vals['supermarket_plu'] = plu
        in_veg = template.categ_id.complete_name == 'Raw Materials / Vegetables'
        vals['pos_categ_ids'] = [(4, (veg_section if in_veg and veg_section else section[kind]).id)]
        if not template.list_price:
            vals['list_price'] = price
            if not template.taxes_id and item_taxes:
                vals['taxes_id'] = [(6, 0, item_taxes.ids)]
        elif abs(template.list_price - price) > 0.005:
            report['Rate in Odoo kept (differs from the scale file)'].append(
                '%s %s: Odoo %.2f, scale %.2f' % (plu, template.name, template.list_price, price))
        if (template.uom_id == kg) != weighed:
            report['Unit in Odoo differs from the scale (kept)'].append(
                '%s %s: Odoo %s, scale %s' % (plu, template.name, template.uom_id.name,
                                               'by weight' if weighed else 'by piece'))
        template.write(vals)
        if barcode and not template.barcode and not weighed:
            if owner:
                report['Barcode already used by another item, not set'].append(
                    '%s %s: %s (%s)' % (plu, name, barcode, owner.display_name))
            else:
                template.product_variant_ids[:1].barcode = barcode
                stats['barcode added to an existing item'] += 1
        if 'supermarket_plu' in vals:
            by_plu[plu] = template
        continue

    if barcode and owner:
        report['Barcode already used by another item, not set'].append(
            '%s %s: %s (%s)' % (plu, name, barcode, owner.display_name))
        barcode = ''
    template = Template.create({
        'name': name, 'type': 'consu', 'is_storable': True, 'company_id': company.id,
        'uom_id': (kg if weighed else unit).id,
        'categ_id': categ[kind].id, 'list_price': price,
        'taxes_id': [(6, 0, item_taxes.ids)], 'supplier_taxes_id': [(5, 0, 0)],
        'sale_ok': True, 'purchase_ok': True, 'available_in_pos': True,
        'pos_categ_ids': [(6, 0, section[kind].ids)],
        'supermarket_plu': plu,
        'barcode': False if weighed else (barcode or False),
    })
    by_plu[plu] = template
    stats['created by weight' if weighed else 'created by piece'] += 1
    if not weighed and not barcode:
        stats['created by piece without a barcode'] += 1

print('SCALE lines: %d' % len(rows))
for key, value in sorted(stats.items()):
    print('SCALE %s: %d' % (key, value))
for key, lines in report.items():
    print('SCALE -- %s: %d' % (key, len(lines)))
    for line in lines:
        print('SCALE      %s' % line)

if COMMIT:
    env.cr.commit()
    print('SCALE committed')
else:
    env.cr.rollback()
    print('SCALE dry run: rolled back (COMMIT=1 to save)')
