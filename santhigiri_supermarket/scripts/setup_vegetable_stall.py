# -*- coding: utf-8 -*-
"""Put the vegetables and fruits on sale at the Supermarket counter.

The Tally import (2026-11-02) brought them in as kitchen ingredients only
(Raw Materials / Vegetables). This makes every item of that category
sellable at the Supermarket counter, in its "Fruits & Vegetables" section;
the kitchen keeps using them as before. Nothing else is changed: rates,
scale codes (PLU) and taxes stay as they are until the client sends them
(fresh produce: no GST).

Safe to rerun. Run with:
    odoo-bin shell -d <db> < santhigiri_supermarket/scripts/setup_vegetable_stall.py
"""

COMPANY_NAME = 'Santhigiri Restaurant & Total Mart'
CATEGORY = 'Raw Materials / Vegetables'

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
assert company, 'Company %s not found' % COMPANY_NAME
env = env(context=dict(env.context, allowed_company_ids=[company.id]))  # noqa: F821

supermarket = env['pos.category'].search([('name', '=', 'Supermarket'), ('parent_id', '=', False)], limit=1)
section = env['pos.category'].search([('name', '=', 'Fruits & Vegetables'), ('parent_id', '=', supermarket.id)],
                                     limit=1)
assert section, 'Supermarket section "Fruits & Vegetables" not found: run Set Up Supermarket first'
counter = env['pos.config'].search([('company_id', '=', company.id), ('name', '=', 'Supermarket')], limit=1)
if counter and counter.limit_categories and section not in counter.iface_available_categ_ids:
    counter.iface_available_categ_ids |= section

items = env['product.template'].search([
    ('company_id', '=', company.id), ('categ_id.complete_name', '=', CATEGORY),
])
todo = items.filtered(lambda t: not t.sale_ok or not t.available_in_pos or section not in t.pos_categ_ids)
for template in todo:
    template.write({
        'sale_ok': True,
        'available_in_pos': True,
        'pos_categ_ids': [(4, section.id)],
    })
env.cr.commit()

no_rate = items.filtered(lambda t: not t.list_price)
no_code = items.filtered(lambda t: not t.supermarket_plu)
print('VEG items: %d, put on sale now: %d' % (len(items), len(todo)))
print('VEG without a rate: %d, without a scale code: %d' % (len(no_rate), len(no_code)))
print('VEG by unit: %s' % {u.name: len(items.filtered(lambda t: t.uom_id == u)) for u in items.uom_id})
