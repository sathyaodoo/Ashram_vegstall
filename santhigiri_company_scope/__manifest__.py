# -*- coding: utf-8 -*-
{
    'name': 'Company Scope - Restaurant & Total Mart',
    'version': '19.0.1.0.0',
    'category': 'Hidden',
    'summary': 'Hide the Hospital and College fields, and their receipt QC and '
               'PO approval, in the Restaurant & Total Mart company',
    'description': """
Company Scope
=============

The database also runs the Hospital (base_hospital_management,
santhigiri_hms) and the College (OpenEduCat, SAMC modules). Their modules
add fields to the shared forms - items, contacts, employees, users,
company, purchase orders, receipts - and two rules that apply in every
company.

A company setting "Hide hospital / college fields" (on for Santhigiri
Restaurant & Total Mart) hides, while that company is active:

* Item: Vaccine, Medicine, Medicine Brand, Pharmacy, Is Procedure / Therapy.
* Contact: Is a Parent, Is a Student, Is Venue.
* Employee: the Santhigiri Roles (Doctor, RMO, Therapist, Dietitian, Intern).
* User: Children, Multi Departments.
* Company: Signature, Institute Detail.
* Purchase Order: Requesting Department, Approval Status, Approve / Reject.
* Transfer: QC buttons and QC Inspection tab, Academic Consumable.

and in that company:

* Receipts do not wait for the Hospital's QC approval (the Stores receipt
  records accepted / rejected quantities instead).
* Purchase Orders are not routed through the Hospital's approval levels.

In every company: the Hospital dashboards' CSS no longer restyles the whole
backend (its .card / select / date-input rules are kept to the dashboards),
and the Hospital's employee fields (doctor, consultation
charge, RMO, therapist ...) are no longer fetched along with other employee
fields, so users without HR rights - POS cashiers - can open the counters.

Confirming a PO that has open alternative RFQs asks what to do with them
again (the Hospital's PO override hid that question).

The Hospital and College modules are not changed. Menus per company are
handled by company_wise_menu.
""",
    'author': 'Oskloud',
    'website': 'https://www.oskloud.com',
    'depends': [
        'base_hospital_management',
        'santhigiri_hms',
        'openeducat_core',
        'openeducat_exam',
        'academic_asset_management',
        # Cashier PIN login on the counters (the employee list it loads).
        'pos_hr',
        # Alternative RFQs: their confirm question, swallowed by the Hospital's override.
        'purchase_requisition',
    ],
    'data': [
        'views/scope_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            # The Hospital dashboards' CSS styled every .card, select and date
            # input in the backend (POS store cards squashed, Stores filters
            # misaligned). Same files with those rules kept to .oh_dashboards.
            ('replace', 'base_hospital_management/static/src/css/pharmacy_dashboard.css',
             'santhigiri_company_scope/static/src/css/hospital/pharmacy_dashboard.css'),
            ('replace', 'base_hospital_management/static/src/css/reception_dashboard.css',
             'santhigiri_company_scope/static/src/css/hospital/reception_dashboard.css'),
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'license': 'LGPL-3',
}
