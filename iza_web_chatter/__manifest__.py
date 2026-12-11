{
    'name': 'IZA Chatter', 
    'summary': 'Adds options for the chatter',
    'description': '''
        This module improves the design of the chatter and adds a user
        preference to set the position of the chatter in the form view.
    ''',
    'version': '19.0.1.2.4',
    'category': 'Tools/UI',
    'license': 'LGPL-3', 
    'author': 'IZA',
    'website': 'http://www.izainfinity.com',
    'depends': [
        'mail',
        'iza_web_colors',
    ],
    'data': [
        'views/res_users.xml',
    ],
    'assets': {
        'web._assets_primary_variables': [
            (
                'after', 
                'web/static/src/scss/primary_variables.scss', 
                'iza_web_chatter/static/src/scss/variables.scss'
            ),
        ],
        'web.assets_backend': [
            'iza_web_chatter/static/src/core/**/*.*',
            'iza_web_chatter/static/src/chatter/*.scss',
            'iza_web_chatter/static/src/chatter/*.xml',
            (
                'after', 
                'mail/static/src/chatter/web_portal/chatter.js', 
                'iza_web_chatter/static/src/chatter/chatter.js'
            ),
            (
                'after', 
                'mail/static/src/chatter/web/form_compiler.js', 
                'iza_web_chatter/static/src/views/form/form_compiler.js'
            ),
            'iza_web_chatter/static/src/views/form/form_renderer.js',
            'iza_web_chatter/static/src/chatter/chatter_popout.js',
        ],
    },
    'images': [
        'static/description/banner.png',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
