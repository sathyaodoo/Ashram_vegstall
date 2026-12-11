{
    'name': 'IZA Colors', 
    'summary': 'Design tokens and configurable brand colors',
    'description': '''
        Foundation of the IZA design system: the semantic color, shape,
        rhythm, typography and motion tokens every other IZA module builds on,
        plus the settings to customize the brand colors of light and dark mode.
    ''',
    'version': '19.0.2.0.0',
    'category': 'Tools/UI',
    'license': 'LGPL-3', 
    'author': 'IZA',
    'website': 'http://www.izainfinity.com',
    'depends': [
        'base_setup',
        'web',
    ],
    'data': [
        'templates/webclient.xml',
        'views/res_config_settings.xml',
    ],
    'assets': {
        'web._assets_primary_variables': [
            (
                'before',
                'web/static/src/scss/primary_variables.scss',
                'iza_web_colors/static/src/scss/colors_light.scss'
            ),
            (
                'before',
                'web/static/src/scss/primary_variables.scss',
                'iza_web_colors/static/src/scss/colors.scss'
            ),
            (
                'before',
                'web/static/src/scss/primary_variables.scss',
                'iza_web_colors/static/src/scss/palette.scss'
            ),
            (
                'before',
                'web/static/src/scss/primary_variables.scss',
                'iza_web_colors/static/src/scss/tokens.scss'
            ),
        ],
        'web._assets_backend_helpers': [
            (
                'before',
                'web/static/src/scss/bootstrap_overridden.scss',
                'iza_web_colors/static/src/scss/bootstrap.scss'
            ),
            'iza_web_colors/static/src/scss/mixins.scss',
        ],
        'web.assets_web_dark': [
            (
                'after',
                'iza_web_colors/static/src/scss/colors.scss',
                'iza_web_colors/static/src/scss/colors_dark.scss'
            ),
        ],
        'web.assets_backend': [
            'iza_web_colors/static/src/scss/root.scss',
        ],
    },
    'images': [
        'static/description/banner.png',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
    'uninstall_hook': '_uninstall_cleanup',
}
