# -*- coding: utf-8 -*-
"""Sample Supermarket items, opening stock and the counter set-up.

Run inside an Odoo shell on the target database:

    SUPERMARKET_COMPANY="Santhigiri Restaurant & Total Mart" \\
    python3 odoo-bin shell -d <db> --addons-path=... \\
        < santhigiri_supermarket/scripts/load_supermarket_samples.py

* Packed items carry an in-store barcode (20 + 10 digits); real items keep
  their printed EAN. Prices are MRP with GST included (5 / 12 / 18%).
* Carrot and Banana are weighed: scale codes 00011 and 00012, priced per kg,
  no GST (fresh produce). Their scale label is 21 + code + grams.
* Opening stock is in the Supermarket and, for a few items, the Main Store
  (to test a requisition). Ghee has a batch expiring in 5 days and
  Biscuits one that expired 2 days ago, so FEFO and the expiry checks show.

Safe to run again: items are matched on their reference, stock is only
added where an item has none. The client's real list replaces these.
DRY_RUN=1 shows the result without saving it.
"""
import os
from datetime import timedelta

from odoo import fields
from odoo.addons.santhigiri_supermarket.models.product import ean13

COMPANY_NAME = os.environ.get('SUPERMARKET_COMPANY', 'Santhigiri Restaurant & Total Mart')

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
if not company:
    raise SystemExit('Company %r not found' % COMPANY_NAME)
env = env(context=dict(env.context, allowed_company_ids=[company.id], tracking_disable=True))  # noqa: F821
setup = company._supermarket_setup()
supermarket, config, section = setup['stock'], setup['pos'], setup['section']
main_store = env['stock.location'].search([('is_main_store', '=', True), ('company_id', '=', company.id)], limit=1)

# ---------------------------------------------------------------- GST
Tax = env['account.tax'].with_company(company).with_context(active_test=False)


def gst_included(rate):
    """The company's 'N% GST S (Incl.)' group: MRP already holds the GST."""
    name = '%s%% GST S (Incl.)' % rate
    tax = Tax.search([('name', '=', name), ('company_id', '=', company.id)], limit=1)
    if tax:
        return tax
    template = env.ref('account.%s_sgst_sale_%s' % (company.id, rate), raise_if_not_found=False)
    template = Tax.browse(template.ids if template else [])
    if not template:
        raise SystemExit('No %s%% GST S tax: is the Indian chart of accounts installed?' % rate)
    children = Tax
    for child in template.children_tax_ids:
        child_name = '%s (Incl.)' % child.name
        children |= Tax.search([('name', '=', child_name), ('company_id', '=', company.id)], limit=1) \
            or child.copy({'name': child_name, 'price_include_override': 'tax_included'})
    tax = template.copy({'name': name, 'description': 'GST %s%% (incl.)' % rate})
    # copy() leaves a group's children behind: link them here.
    tax.write({'price_include_override': 'tax_included', 'children_tax_ids': [(6, 0, children.ids)], 'active': True})
    tax.children_tax_ids.write({'active': True})
    return tax


GST = {rate: gst_included(rate) for rate in (5, 12, 18)}
GST[0] = Tax

# ---------------------------------------------------------------- sections
Categ = env['product.category']
root = Categ.search([('name', '=', 'Supermarket'), ('parent_id', '=', False)], limit=1) \
    or Categ.create({'name': 'Supermarket'})
PosCateg = env['pos.category'].sudo()
SECTIONS = ['Packaged Foods', 'Personal Care', 'Pooja Items', 'Ayurveda', 'Fruits & Vegetables']
categ, pos_categ = {}, {}
for name in SECTIONS:
    categ[name] = Categ.search([('name', '=', name), ('parent_id', '=', root.id)], limit=1) \
        or Categ.create({'name': name, 'parent_id': root.id})
    pos_categ[name] = PosCateg.search([('name', '=', name), ('parent_id', '=', section.id)], limit=1) \
        or PosCateg.create({'name': name, 'parent_id': section.id})
config.iface_available_categ_ids = [(4, c.id) for c in pos_categ.values()]

# ---------------------------------------------------------------- items
kg = env.ref('uom.product_uom_kgm')
unit = env.ref('uom.product_uom_unit')
#: ref, name, section, MRP, GST %, HSN, shelf life (days, 0 = no expiry), cost, scale code
ITEMS = [
    ('SM-001', 'Santhigiri Ghee 500 ml', 'Packaged Foods', 420, 12, '0405', 270, 340, None),
    ('SM-002', 'Pure Honey 250 g', 'Packaged Foods', 180, 5, '0409', 365, 135, None),
    ('SM-003', 'Coconut Oil 1 L', 'Packaged Foods', 260, 5, '1513', 180, 215, None),
    ('SM-004', 'Marie Biscuits 200 g', 'Packaged Foods', 30, 18, '1905', 180, 24, None),
    ('SM-005', 'Tea Powder 250 g', 'Packaged Foods', 140, 5, '0902', 365, 110, None),
    ('SM-006', 'Sandal Soap 100 g', 'Personal Care', 45, 18, '3401', 730, 34, None),
    ('SM-007', 'Herbal Tooth Powder 100 g', 'Personal Care', 60, 18, '3306', 730, 42, None),
    ('SM-008', 'Agarbatti 100 sticks', 'Pooja Items', 80, 5, '3307', 0, 55, None),
    ('SM-009', 'Cotton Wicks (pack)', 'Pooja Items', 25, 12, '5601', 0, 15, None),
    ('SM-010', 'Chyavanaprasam 500 g', 'Ayurveda', 350, 12, '3004', 540, 270, None),
    ('SM-011', 'Carrot', 'Fruits & Vegetables', 60, 0, '0706', 7, 40, '00011'),
    ('SM-012', 'Banana Nendran', 'Fruits & Vegetables', 70, 0, '0803', 5, 48, '00012'),
]
Product = env['product.product']
products = {}
for ref, name, sect, price, rate, hsn, days, cost, plu in ITEMS:
    product = Product.search([('default_code', '=', ref), ('company_id', 'in', [company.id, False])], limit=1)
    vals = {
        'name': name, 'default_code': ref, 'type': 'consu', 'is_storable': True,
        'sale_ok': True, 'purchase_ok': True, 'available_in_pos': True,
        'categ_id': categ[sect].id, 'pos_categ_ids': [(6, 0, pos_categ[sect].ids)],
        'list_price': price, 'standard_price': cost,
        'uom_id': (kg if plu else unit).id,
        'taxes_id': [(6, 0, GST[rate].ids)],
        'company_id': company.id,
    }
    if 'l10n_in_hsn_code' in Product._fields:
        vals['l10n_in_hsn_code'] = hsn
    if days:
        vals.update({'tracking': 'lot', 'use_expiration_date': True, 'expiration_time': days,
                     'alert_time': min(15, max(days // 4, 1)), 'removal_time': 0, 'use_time': 0})
    if plu:
        vals['supermarket_plu'] = plu
    else:
        vals['barcode'] = ean13('20' + ref.replace('SM-', '').zfill(10))
    if product:
        product.write({k: v for k, v in vals.items() if k not in ('tracking', 'use_expiration_date')})
    else:
        product = Product.create(vals)
    products[ref] = product

# ---------------------------------------------------------------- stock
Quant = env['stock.quant'].sudo()
Lot = env['stock.lot']
end_of_day = env['stock.move']._stores_end_of_day
today = fields.Date.context_today(company)


def add_stock(product, location, qty, days=None, lot_name='OPENING'):
    lot = Lot
    if product.tracking == 'lot':
        days = product.expiration_time if days is None else days
        lot = Lot.search([('name', '=', lot_name), ('product_id', '=', product.id), ('company_id', '=', company.id)],
                         limit=1) or Lot.create({
                             'name': lot_name, 'product_id': product.id, 'company_id': company.id,
                             'expiration_date': end_of_day(today + timedelta(days=days)),
                         })
    Quant.with_context(inventory_mode=True).create({
        'product_id': product.id, 'location_id': location.id, 'lot_id': lot.id, 'inventory_quantity': qty,
    }).with_context(inventory_name='Supermarket opening stock').action_apply_inventory()


STOCK = {
    'SM-001': 12, 'SM-002': 20, 'SM-003': 15, 'SM-004': 40, 'SM-005': 18, 'SM-006': 50,
    'SM-007': 25, 'SM-008': 30, 'SM-009': 40, 'SM-010': 10, 'SM-011': 25, 'SM-012': 30,
}
report = []
for ref, qty in STOCK.items():
    product = products[ref]
    if product.with_context(location=supermarket.id).qty_available:
        report.append('%s: has stock, left as is' % product.name)
        continue
    add_stock(product, supermarket, qty)
    report.append('%s: %g %s' % (product.name, qty, product.uom_id.name))
# A Ghee batch close to its date (sells first) and an expired Biscuits batch (never sells).
if not Lot.search([('name', '=', 'GHEE-SOON'), ('product_id', '=', products['SM-001'].id)]):
    add_stock(products['SM-001'], supermarket, 3, days=5, lot_name='GHEE-SOON')
if not Lot.search([('name', '=', 'BISC-OLD'), ('product_id', '=', products['SM-004'].id)]):
    add_stock(products['SM-004'], supermarket, 6, days=-2, lot_name='BISC-OLD')
if main_store:
    for ref, qty in (('SM-001', 24), ('SM-006', 100)):
        if not products[ref].with_context(location=main_store.id).qty_available:
            add_stock(products[ref], main_store, qty, lot_name='MAIN-OPENING')

print('SUPERMARKET: warehouse %s, counter "%s", %s items' % (
    setup['warehouse'].code, config.name, len(products)))
for ref, product in products.items():
    print('  %s %-28s %-15s Rs %7.2f  %s' % (ref, product.name, product.barcode, product.list_price,
                                            ', '.join(product.taxes_id.mapped('name')) or 'no GST'))
for line in report:
    print('  ' + line)

if os.environ.get('DRY_RUN'):
    env.cr.rollback()
    print('DRY RUN: nothing saved')
else:
    env.cr.commit()
