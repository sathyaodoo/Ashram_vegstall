{
    'name': 'IZA Backend Theme',
    'summary': 'Enterprise backend design system for Odoo Community',
    'description': '''
        A premium, token driven design system for the Odoo Community backend.
        Ships a light theme, a dark theme and a system-follows-OS mode, a
        collapsible application rail, a searchable application launcher, the
        command palette in the navbar, and a comfortable/compact density
        switch. Appearance and density are stored per user, brand colors per
        company.

        Also replaces Odoo's loading indicators with token driven ones that
        follow the active scheme and brand color, turns the form's Save and
        Discard icons into labelled buttons grouped with a Back action, and
        slides an on-screen note in when a record is created, saved or changes
        status - on every model, standard or custom.
    ''',
    'version': '19.0.2.2.1',
    'category': 'Themes/Backend',
    'license': 'LGPL-3',
    'author': 'IZA',
    'website': 'http://www.izainfinity.com',
    'depends': [
        'iza_web_chatter',
        'iza_web_dialog',
        'iza_web_appsbar',
        'iza_web_colors',
        # Auto-installed anyway; named so the module graph puts it before this
        # one and `tour.scss` can be slotted after the stylesheet it corrects.
        'web_tour',
    ],
    'excludes': [
        'web_enterprise',
    ],
    'data': [
        'data/action_toast_parameters.xml',
        'templates/web_layout.xml',
        'templates/login.xml',
        'views/res_users.xml',
        'views/res_config_settings.xml',
    ],
    'assets': {
        # Compile-time tokens. Appended, so they land after Odoo's own
        # `*.variables.scss` files and can override them without `!important`.
        'web._assets_primary_variables': [
            'iza_web_theme/static/src/scss/colors.scss',
            'iza_web_theme/static/src/scss/tokens.scss',
            'iza_web_theme/static/src/scss/shell.scss',
        ],
        # Dark overrides slot between the shell tokens and the Odoo mapping, so
        # the mapping always reads the surfaces of the scheme being compiled.
        'web.assets_web_dark': [
            (
                'after',
                'iza_web_theme/static/src/scss/tokens.scss',
                'iza_web_theme/static/src/scss/tokens.dark.scss'
            ),
        ],
        'web.assets_backend': [
            # Runtime tokens first, then the component layers.
            'iza_web_theme/static/src/scss/root.scss',
            'iza_web_theme/static/src/scss/typography.scss',
            'iza_web_theme/static/src/scss/layout.scss',
            'iza_web_theme/static/src/scss/controlpanel.scss',
            # Form view design system. Ordered from the vocabulary outward:
            # tokens, then the shell, then what sits inside it.
            'iza_web_theme/static/src/scss/form/tokens.scss',
            'iza_web_theme/static/src/scss/form/sheet.scss',
            'iza_web_theme/static/src/scss/form/groups.scss',
            'iza_web_theme/static/src/scss/form/fields.scss',
            'iza_web_theme/static/src/scss/form/notebook.scss',
            'iza_web_theme/static/src/scss/form/relational.scss',
            'iza_web_theme/static/src/scss/form/buttons.scss',
            'iza_web_theme/static/src/scss/form/chatter.scss',
            'iza_web_theme/static/src/scss/form/focus.scss',
            'iza_web_theme/static/src/scss/form/settings.scss',
            'iza_web_theme/static/src/scss/lists.scss',
            'iza_web_theme/static/src/scss/kanban.scss',
            'iza_web_theme/static/src/scss/command_palette.scss',
            'iza_web_theme/static/src/scss/toasts.scss',
            # Same specificity as the rules it corrects, so it has to win on
            # order rather than on weight.
            (
                'after',
                'web_tour/static/src/scss/tour_pointer.scss',
                'iza_web_theme/static/src/scss/tour.scss',
            ),
            'iza_web_theme/static/src/scss/interactions.scss',
            'iza_web_theme/static/src/scss/utilities.scss',
            'iza_web_theme/static/src/webclient/**/*.scss',
            'iza_web_theme/static/src/webclient/**/*.xml',
            'iza_web_theme/static/src/webclient/**/*.js',
            'iza_web_theme/static/src/views/**/*.scss',
            'iza_web_theme/static/src/views/**/*.xml',
            'iza_web_theme/static/src/views/**/*.js',
        ],
        # The sign-in pages. This is the only place the suite touches the
        # public bundle, and every rule in it is scoped to `.iza_auth`, so an
        # ordinary website page carries nothing but the few hundred bytes of
        # selectors that never match it.
        'web.assets_frontend': [
            'iza_web_theme/static/src/scss/frontend/auth_tokens.scss',
            # Reassigns the `$iza-*` seeds to their dark values, so the block
            # that follows can derive the dark tokens from the same source the
            # backend uses instead of repeating them. Nothing after it reads
            # those variables - `auth.scss` works through custom properties.
            'iza_web_colors/static/src/scss/colors_dark.scss',
            'iza_web_theme/static/src/scss/frontend/auth_tokens.dark.scss',
            'iza_web_theme/static/src/scss/frontend/auth.scss',
        ],
    },
    'images': [
        'static/description/banner.png',
        'static/description/theme_screenshot.png'
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
    'post_init_hook': '_setup_module',
    'uninstall_hook': '_uninstall_cleanup',
}
