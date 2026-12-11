from odoo import api, SUPERUSER_ID

# Fields on `res.users` that the general settings form writes an `ir.default`
# for, and that must never be left holding a blank value.
USER_DEFAULT_FIELDS = (
    'sidebar_type',
    'theme_appearance',
    'theme_density',
)


def migrate(cr, version):
    """Remove blank `ir.default` rows left by an earlier settings save.

    Saving General Settings while one of these dropdowns was empty stored the
    emptiness as the default for every new user. `sidebar_type` is required and
    its column is NOT NULL, so creating any user then failed outright - and the
    settings form, reading the same empty row back, could not be used to
    correct it.

    `set_values` no longer stores a blank value; this clears up the databases
    where one was already stored.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    for field_name in USER_DEFAULT_FIELDS:
        env['ir.default']._iza_discard_blank('res.users', field_name)
