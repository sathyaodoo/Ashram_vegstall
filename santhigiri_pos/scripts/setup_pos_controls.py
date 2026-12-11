# -*- coding: utf-8 -*-
"""BRS 7 POS set-up for the Restaurant & Total Mart company (run once per database).

    python3 odoo-bin shell -d <db> --addons-path=... < santhigiri_pos/scripts/setup_pos_controls.py

* One sales journal per counter (BRS 7.1 "Sales Journal"): "<Counter> Sales"
  (code from the counter name, e.g. RSTPS / SMKPS) set as the counter's
  Point of Sale journal. Sessions closed before keep their entries in the
  old shared "Point of Sale" journal. Counters with an open session are
  skipped (close the session and run again).
* Card and UPI payment methods ask for the settlement reference.

Safe to run again.
"""
COMPANY_NAME = 'Santhigiri Restaurant & Total Mart'

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
assert company, 'Company %s not found' % COMPANY_NAME
Journal = env['account.journal'].with_company(company)  # noqa: F821

for config in env['pos.config'].search([('company_id', '=', company.id)]):  # noqa: F821
    name = '%s Sales' % config.name
    journal = Journal.search([('company_id', '=', company.id), ('name', '=', name)], limit=1)
    if not journal:
        code = (''.join(ch for ch in config.name.upper() if ch.isalpha())[:3] + 'PS')
        n = 1
        while Journal.search_count([('company_id', '=', company.id), ('code', '=', code)]):
            code = '%s%d' % (code[:4], n)
            n += 1
        journal = Journal.create({
            'name': name, 'code': code, 'type': 'general', 'company_id': company.id,
        })
        print('Created journal %s (%s)' % (journal.name, journal.code))
    if config.journal_id == journal:
        print('%s: already posts to %s' % (config.name, journal.name))
    elif config.current_session_id:
        print('%s: SKIPPED - session %s is open; close it and run again'
              % (config.name, config.current_session_id.name))
    else:
        config.journal_id = journal
        print('%s: now posts to %s' % (config.name, journal.name))

methods = env['pos.payment.method'].search([  # noqa: F821
    ('company_id', '=', company.id), ('name', 'in', ['Card', 'UPI']),
]).filtered(lambda m: m.type == 'bank')  # 'type' is computed, not stored
methods.control_require_reference = True
print('Ask Reference on: %s' % ', '.join(methods.mapped('name')))
env.cr.commit()  # noqa: F821
