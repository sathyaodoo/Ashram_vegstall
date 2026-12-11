{
    'name': 'IZA Attendance',
    'summary': 'Welcoming check-in dialog for the attendance systray',
    'description': '''
        Replaces the small attendance dropdown in the navbar with a full
        dialog. It greets the employee by time of day, shows the live time,
        today's worked hours and the check-in state, and reminds them to turn
        on their task before they start working.

        Checking out is refused while the employee still has project tasks in
        an In Progress stage; the dialog lists them so they can be closed
        first.

        A second tab records client visits: pick the project, stamp in on the
        way out and out on the way back, with the browser's location recorded
        alongside each stamp when it is offered. A visit can only be opened
        from inside an attendance, and an open visit holds the check out the
        same way an In Progress task does. Officers read them back under
        Attendances / Client Visits.

        Employees Administrators also get a birthday banner in the dialog:
        whose birthday is today or in the next seven days, and the age they
        are turning.
        Employees / Reporting / Upcoming Birthdays lists every employee's next
        birthday beyond that week. A second banner beside it lists who is on
        approved time off today, with the type and until when.

        A visit's Create Expense button files an expense for the employee,
        charged to the visit's project and linked back to the visit, with the
        receipts attached or photographed on the spot from a phone. The
        expense goes into its own expense report, which is submitted for
        approval straight away.
    ''',
    'version': '19.0.3.3.0',
    'category': 'Human Resources/Attendances',
    'license': 'LGPL-3',
    'author': 'IZA',
    'website': 'http://www.izainfinity.com',
    # `project` is a hard dependency now rather than a soft one: a client visit
    # is recorded against a project, so there is no version of this module that
    # is useful without it. `hr_holidays` for the same reason: the on leave
    # banner reads approved time off. `project_hr_expense` because a visit's
    # expenses are charged to its project.
    'depends': ['hr_attendance', 'hr_holidays', 'mail', 'project', 'project_hr_expense'],
    'data': [
        'security/ir.model.access.csv',
        'security/iza_client_visit_rules.xml',
        'views/iza_client_visit_views.xml',
        'views/hr_employee_views.xml',
        'views/hr_employee_birthday_views.xml',
        'views/hr_expense_views.xml',
        'wizard/iza_client_visit_expense_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'iza_attendance/static/src/attendance_greeting/*',
            'iza_attendance/static/src/attachment_camera/*',
        ],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
}
