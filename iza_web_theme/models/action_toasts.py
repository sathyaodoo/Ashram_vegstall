import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

# Prefix for every ir.config_parameter the toasts own.
PARAM_PREFIX = 'iza_web_theme.toast_'

# The shape the browser receives, and the fallback if anything goes wrong
# reading the parameters. Keeping the defaults here (rather than only in the
# JS) means a half-configured database still behaves sensibly.
DEFAULT_CONFIG = {
    'enabled': True,
    'position': 'top-right',
    'duration': 3000,
    'status_duration': 6000,
    'on_create': True,
    'on_save': True,
    'on_status': True,
    'excluded_models': [],
}

# settings field -> parameter suffix. One table drives get_values, set_values
# and the config the browser receives, so the three can never drift apart.
PARAM_FIELDS = {
    'iza_toast_enabled': 'enabled',
    'iza_toast_position': 'position',
    'iza_toast_duration': 'duration',
    'iza_toast_status_duration': 'status_duration',
    'iza_toast_on_create': 'on_create',
    'iza_toast_on_save': 'on_save',
    'iza_toast_on_status': 'on_status',
    'iza_toast_excluded_models': 'excluded_models',
}

# Models that must never raise a toast, whatever the configuration says.
# Settings screens save constantly and wizards are conversations, not records -
# announcing either is pure noise.
ALWAYS_EXCLUDED = (
    'res.config.settings',
    'base.language.install',
    'base.module.upgrade',
)


def to_bool(value, default):
    """Coerce an ir.config_parameter value to a bool.

    Needed because parameters are stored as text: ``bool('False')`` is True,
    which would silently turn every "off" switch back on.
    """
    if value is None or value is False or value == '':
        return default
    return str(value).strip().lower() in ('1', 'true', 't', 'yes', 'on')


def to_int(value, default, minimum=500, maximum=60000):
    """Coerce a parameter to a sane millisecond duration."""
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


class ResConfigSettings(models.TransientModel):
    """The toast configuration, read and written as plain parameters.

    Split into its own file rather than added to `res_config_settings.py`: the
    toasts are a self-contained feature of the theme, and keeping their fields,
    their coercion helpers and their defaults together is what makes them
    readable as one thing.
    """

    _inherit = 'res.config.settings'

    # -- Fields --------------------------------------------------------------
    #
    # These deliberately do NOT use `config_parameter=`.
    #
    # That shortcut stores a False boolean as an empty value, and an empty
    # value deletes the parameter - so "off" and "never configured" end up
    # indistinguishable. Every switch here defaults to ON, so an absent
    # parameter has to mean ON, which would make turning one off impossible.
    # Writing the values explicitly in `set_values` keeps False a real,
    # stored False.

    iza_toast_enabled = fields.Boolean(
        string='Action Toasts',
        help='Show an on-screen note when a record is created, saved, or '
             'changes status.',
    )
    iza_toast_position = fields.Selection([
        ('top-right', 'Top right'),
        ('top-center', 'Top centre'),
        ('bottom-right', 'Bottom right'),
        ('bottom-left', 'Bottom left'),
    ], string='Position')
    iza_toast_duration = fields.Integer(
        string='Display Time (ms)',
        help='How long an ordinary note stays on screen. Hovering over a note '
             'pauses its countdown.',
    )
    iza_toast_status_duration = fields.Integer(
        string='Status Display Time (ms)',
        help='Status changes usually deserve a longer look than a plain save.',
    )
    iza_toast_on_create = fields.Boolean(string='On Create')
    iza_toast_on_save = fields.Boolean(string='On Save')
    iza_toast_on_status = fields.Boolean(string='On Status Change')
    iza_toast_excluded_models = fields.Char(
        string='Excluded Models',
        help='Comma-separated technical model names that should stay quiet, '
             'e.g. mail.compose.message, ir.attachment.',
    )

    # -- Read / write --------------------------------------------------------

    @api.model
    def get_values(self):
        result = super().get_values()
        config = self._get_action_toast_config()
        result.update({
            'iza_toast_enabled': config['enabled'],
            'iza_toast_position': config['position'],
            'iza_toast_duration': config['duration'],
            'iza_toast_status_duration': config['status_duration'],
            'iza_toast_on_create': config['on_create'],
            'iza_toast_on_save': config['on_save'],
            'iza_toast_on_status': config['on_status'],
            # The always-excluded models are enforced in code, so the field
            # shows only what the administrator added.
            'iza_toast_excluded_models': self.env['ir.config_parameter']
            .sudo().get_param(PARAM_PREFIX + 'excluded_models') or '',
        })
        return result

    def set_values(self):
        super().set_values()
        set_param = self.env['ir.config_parameter'].sudo().set_param
        for field_name, suffix in PARAM_FIELDS.items():
            value = self[field_name]
            if isinstance(value, bool):
                # Store the word, never an empty string: set_param deletes the
                # parameter when the value is empty. This branch must come
                # first - False is also caught by the emptiness test below.
                value = 'True' if value else 'False'
            elif value is False or value is None:
                value = ''
            else:
                value = str(value)
            set_param(PARAM_PREFIX + suffix, value)

    # -- The contract with the browser ---------------------------------------

    @api.model
    def _get_action_toast_config(self):
        """The configuration as the browser needs it, fully coerced.

        Read with sudo: every user needs their own toasts to behave, and no
        user needs read access to ir.config_parameter to get them.
        """
        get_param = self.env['ir.config_parameter'].sudo().get_param

        def param(name):
            return get_param(PARAM_PREFIX + name)

        excluded = set(ALWAYS_EXCLUDED)
        raw = param('excluded_models') or ''
        excluded.update(
            part.strip() for part in raw.replace('\n', ',').split(',')
            if part.strip()
        )
        return {
            'enabled': to_bool(param('enabled'), DEFAULT_CONFIG['enabled']),
            'position': param('position') or DEFAULT_CONFIG['position'],
            'duration': to_int(param('duration'), DEFAULT_CONFIG['duration']),
            'status_duration': to_int(
                param('status_duration'), DEFAULT_CONFIG['status_duration']),
            'on_create': to_bool(param('on_create'), DEFAULT_CONFIG['on_create']),
            'on_save': to_bool(param('on_save'), DEFAULT_CONFIG['on_save']),
            'on_status': to_bool(param('on_status'), DEFAULT_CONFIG['on_status']),
            'excluded_models': sorted(excluded),
        }
