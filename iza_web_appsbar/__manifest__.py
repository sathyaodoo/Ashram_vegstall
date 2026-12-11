{
    'name': 'IZA AppsBar', 
    'summary': 'Application navigation rail for the backend',
    'description': '''
        Adds a navigation rail to the main screen listing every installed
        application. The rail can be shown with labels, collapsed to icons with
        tooltips, or hidden, and the choice is stored per user.
    ''',
    'version': '19.0.2.2.0',
    'category': 'Tools/UI',
    'license': 'LGPL-3', 
    'author': 'IZA',
    'website': 'http://www.izainfinity.com',
    'depends': [
        'base_setup',
        'iza_web_colors',
        'web',
    ],
    'data': [
        'templates/webclient.xml',
        'views/res_users.xml',
        'views/res_config_settings.xml',
    ],
    'assets': {
        'web._assets_primary_variables': [
            'iza_web_appsbar/static/src/scss/variables.scss',
        ],
        'web._assets_backend_helpers': [
            'iza_web_appsbar/static/src/scss/mixins.scss',
        ],
        'web.assets_web_dark': [
            (
                'after',
                'iza_web_appsbar/static/src/scss/variables.scss',
                'iza_web_appsbar/static/src/scss/variables.dark.scss',
            ),
        ],
        'web.assets_backend': [
            (
                'after',
                'web/static/src/webclient/webclient.js',
                'iza_web_appsbar/static/src/webclient/webclient.js',
            ),
            (
                'after',
                'web/static/src/webclient/webclient.xml',
                'iza_web_appsbar/static/src/webclient/webclient.xml',
            ),
            (
                'after',
                'web/static/src/webclient/webclient.js',
                'iza_web_appsbar/static/src/webclient/menus/app_menu_service.js',
            ),
            (
                'after',
                'web/static/src/webclient/webclient.js',
                'iza_web_appsbar/static/src/webclient/appsbar/appsbar.js',
            ),
            'iza_web_appsbar/static/src/scss/root.scss',
            'iza_web_appsbar/static/src/webclient/webclient.scss',
            'iza_web_appsbar/static/src/webclient/appsbar/app_flyout.js',
            'iza_web_appsbar/static/src/webclient/appsbar/app_flyout.xml',
            'iza_web_appsbar/static/src/webclient/appsbar/app_flyout.scss',
            'iza_web_appsbar/static/src/webclient/appsbar/appsbar.xml',
            'iza_web_appsbar/static/src/webclient/appsbar/appsbar.scss',
        ],
    },
    'images': [
        'static/description/banner.png',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
    'post_init_hook': '_setup_module',
}
