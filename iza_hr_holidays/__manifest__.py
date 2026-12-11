{
    'name': 'IZA Time Off',
    'summary': 'Time Off wording for IZA',
    'description': '''
        Time Off customisations for IZA.

        The free text field on a time off request is called Dependencies
        rather than Description: what the approver needs from it is who covers
        the work while the person is away, not a summary of the request they
        are already looking at. Renamed on the field itself, so every form,
        kanban card, filter and export follows, and the placeholder in the
        request dialog asks for the same thing the label does.
    ''',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Time Off',
    'license': 'LGPL-3',
    'author': 'IZA',
    'website': 'http://www.izainfinity.com',
    'depends': ['hr_holidays'],
    'data': [
        'views/hr_leave_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
