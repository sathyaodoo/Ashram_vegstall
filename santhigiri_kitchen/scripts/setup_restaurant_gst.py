# -*- coding: utf-8 -*-
"""Restaurant GST: 5% (CGST 2.5% + SGST 2.5%) included in the menu price.

Run inside an Odoo shell on the target database:

    KITCHEN_COMPANY="Santhigiri Restaurant & Total Mart" \\
    python3 odoo-bin shell -d <db> --addons-path=... \\
        < santhigiri_kitchen/scripts/setup_restaurant_gst.py

Restaurant service (SAC 996331) is 5% GST without input tax credit. Menu
prices include it: a Rs 80 plate is billed as Rs 76.19 + Rs 3.81 GST.

Indian chart (l10n_in) only. Safe to run again: the included taxes are
created once, and every dish of the company gets them with SAC 996331.
"""
import os

COMPANY_NAME = os.environ.get('KITCHEN_COMPANY', 'Santhigiri Restaurant & Total Mart')
SAC_RESTAURANT = '996331'
INCLUDED_NAME = '5% GST S (Incl.)'

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
if not company:
    raise SystemExit('Company %r not found' % COMPANY_NAME)
env = env(context=dict(env.context, allowed_company_ids=[company.id], tracking_disable=True))  # noqa: F821
Tax = env['account.tax'].with_company(company).with_context(active_test=False)

template = env.ref('account.%s_sgst_sale_5' % company.id, raise_if_not_found=False)
# Inactive in the chart: read the group's children with active_test off.
template = Tax.browse(template.ids if template else [])
if not template:
    raise SystemExit('No 5%% GST S tax for %s: is the Indian chart of accounts installed?' % company.name)

children = Tax
for child in template.children_tax_ids:
    name = '%s (Incl.)' % child.name
    children |= Tax.search([('name', '=', name), ('company_id', '=', company.id)], limit=1) or child.copy({
        'name': name,
        'price_include_override': 'tax_included',
    })
gst = Tax.search([('name', '=', INCLUDED_NAME), ('company_id', '=', company.id)], limit=1) or template.copy({
    'name': INCLUDED_NAME,
    'description': 'GST 5% (incl.)',
})
# copy() leaves a group's children behind: link them here.
gst.write({'price_include_override': 'tax_included', 'children_tax_ids': [(6, 0, children.ids)]})
gst.write({'active': True})
gst.children_tax_ids.write({'active': True})

dishes = env['product.template'].search([
    ('kitchen_item_type', '=', 'dish'),
    ('company_id', 'in', [company.id, False]),
])
vals = {'taxes_id': [(6, 0, gst.ids)]}
if 'l10n_in_hsn_code' in dishes._fields:
    vals['l10n_in_hsn_code'] = SAC_RESTAURANT
dishes.write(vals)

check = gst.compute_all(80.0)
env.cr.commit()
print('RESTAURANT GST: %s on %s dishes (%s). Rs 80 -> base %.2f + tax %s = %.2f' % (
    gst.name, len(dishes), ', '.join(dishes.mapped('name')), check['total_excluded'],
    ' + '.join('%s %.2f' % (t['name'], t['amount']) for t in check['taxes']), check['total_included'],
))
