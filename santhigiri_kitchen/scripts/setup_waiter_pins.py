# -*- coding: utf-8 -*-
"""Sample restaurant staff with POS PIN logins (pos_hr).

Run inside an Odoo shell on the target database:

    KITCHEN_COMPANY="Santhigiri Restaurant & Total Mart" \\
    python3 odoo-bin shell -d <db> --addons-path=... \\
        < santhigiri_kitchen/scripts/setup_waiter_pins.py

Each waiter picks their name on the POS and enters a 4-digit PIN, so
orders, kitchen tickets and "ready" alerts carry the real waiter.

* Waiters: minimal access - orders, Send, bill, payment; no refunds.
* Cashier: basic access - adds refunds.
* Manager: full access - cash in / out, closing the register. The
  Administrator's employee gets this role and PIN 9999.

The PINs are temporary: each person changes theirs under Employees.
Safe to run again: employees are matched on name, PINs are only set where
there is none. The client replaces the sample names with the real staff.
"""
import os

COMPANY_NAME = os.environ.get('KITCHEN_COMPANY', 'Santhigiri Restaurant & Total Mart')

#: name, job, POS access, temporary PIN
STAFF = [
    ('Waiter 1', 'Waiter', 'minimal', '1111'),
    ('Waiter 2', 'Waiter', 'minimal', '2222'),
    ('Waiter 3', 'Waiter', 'minimal', '3333'),
    ('Cashier 1', 'Cashier', 'basic', '4444'),
]
MANAGER_PIN = '9999'

company = env['res.company'].search([('name', '=', COMPANY_NAME)], limit=1)  # noqa: F821
if not company:
    raise SystemExit('Company %r not found' % COMPANY_NAME)
env = env(context=dict(env.context, allowed_company_ids=[company.id], tracking_disable=True))  # noqa: F821
Employee = env['hr.employee'].sudo().with_company(company)

configs = env['pos.config'].search([('company_id', '=', company.id), ('is_kitchen_pos', '=', True)])
if not configs:
    raise SystemExit('No restaurant POS for %s: run Kitchen > Configuration > Set Up Kitchen.' % company.name)

access = {'minimal': Employee, 'basic': Employee, 'advanced': Employee}
for name, job, level, pin in STAFF:
    employee = Employee.search([('name', '=', name), ('company_id', '=', company.id)], limit=1)
    if not employee:
        employee = Employee.create({'name': name, 'job_title': job, 'company_id': company.id})
    if not employee.pin:
        employee.pin = pin
    access[level] |= employee

# The Administrator keeps full access (the shell runs as the system bot,
# which must not get a login).
for user in env.ref('base.user_admin'):
    manager = user.with_company(company).employee_id.filtered(lambda e: e.company_id == company)
    if not manager:
        user.with_company(company).action_create_employee()
        manager = user.with_company(company).employee_id
    if not manager.pin:
        manager.pin = MANAGER_PIN
    access['advanced'] |= manager

configs.write({
    'module_pos_hr': True,
    'minimal_employee_ids': [(6, 0, access['minimal'].ids)],
    'basic_employee_ids': [(6, 0, access['basic'].ids)],
    'advanced_employee_ids': [(6, 0, access['advanced'].ids)],
})
env.cr.commit()
for config in configs:
    print('POS PIN LOGIN on %s:' % config.name)
    for level, field in (('Waiter', 'minimal_employee_ids'), ('Cashier', 'basic_employee_ids'),
                         ('Manager', 'advanced_employee_ids')):
        for employee in config[field]:
            print('  %-8s %-20s PIN %s' % (level, employee.name, employee.pin or '-'))
