# -*- coding: utf-8 -*-
"""Sample Supermarket cashiers with POS PIN logins and price control.

Run inside an Odoo shell on the target database:

    SUPERMARKET_COMPANY="Santhigiri Restaurant & Total Mart" \\
    python3 odoo-bin shell -d <db> --addons-path=... \\
        < santhigiri_supermarket/scripts/setup_supermarket_cashiers.py

* Cashiers: basic access - scan, bill, take payment, refunds and line
  discounts; they cannot change a price.
* Manager: full access - changes prices, cash in / out, closes the
  register. The Administrator's employee gets this role (PIN 9999 if it
  has none yet).

For tighter control set a cashier to minimal access on the counter: no
refunds and no discounts either - a manager logs in with their PIN for
those.

The PINs are temporary: each person changes theirs under Employees.
Safe to run again: employees are matched on name, PINs are only set where
there is none. The client replaces the sample names with the real staff.
"""
import os

COMPANY_NAME = os.environ.get('SUPERMARKET_COMPANY', 'Santhigiri Restaurant & Total Mart')

#: name, job, temporary PIN
CASHIERS = [
    ('Supermarket Cashier 1', 'Cashier', '5555'),
    ('Supermarket Cashier 2', 'Cashier', '6666'),
]
MANAGER_PIN = '9999'

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
if not company:
    raise SystemExit('Company %r not found' % COMPANY_NAME)
env = env(context=dict(env.context, allowed_company_ids=[company.id], tracking_disable=True))  # noqa: F821
Employee = env['hr.employee'].sudo().with_company(company)

config = company._supermarket_pos()
if not config:
    raise SystemExit('No Supermarket counter for %s: run Supermarket > Configuration > Set Up Supermarket.'
                     % company.name)

cashiers = Employee
for name, job, pin in CASHIERS:
    employee = Employee.search([('name', '=', name), ('company_id', '=', company.id)], limit=1)
    if not employee:
        employee = Employee.create({'name': name, 'job_title': job, 'company_id': company.id})
    if not employee.pin:
        employee.pin = pin
    cashiers |= employee

managers = Employee
for user in env.ref('base.user_admin'):
    manager = user.with_company(company).employee_id.filtered(lambda e: e.company_id == company)
    if not manager:
        user.with_company(company).action_create_employee()
        manager = user.with_company(company).employee_id
    if not manager.pin:
        manager.pin = MANAGER_PIN
    managers |= manager

config.write({
    'module_pos_hr': True,
    'restrict_price_control': True,
    'basic_employee_ids': [(6, 0, cashiers.ids)],
    'advanced_employee_ids': [(6, 0, managers.ids)],
})
env.cr.commit()
print('POS PIN LOGIN on %s (prices: managers only):' % config.name)
for level, field in (('Cashier', 'basic_employee_ids'), ('Minimal', 'minimal_employee_ids'),
                     ('Manager', 'advanced_employee_ids')):
    for employee in config[field]:
        print('  %-8s %-24s PIN %s' % (level, employee.name, employee.pin or '-'))
