from odoo import fields, models


class ResConfigSettings(models.TransientModel):

    _inherit = 'res.config.settings'

    #----------------------------------------------------------
    # Fields
    #----------------------------------------------------------

    appbar_image = fields.Binary(
        related='company_id.appbar_image',
        readonly=False
    )

    # Starting point for new users; each of them can still change it in their
    # own preferences.
    #----------------------------------------------------------
    # Defaults for new users
    #----------------------------------------------------------

    # The `default_*` fields on this form are written to `ir.default` by Odoo's
    # own `set_values`, which stores whatever the field holds - including
    # nothing at all.
    #
    # A stored "nothing" is not the same as no row: `default_get` finds it and
    # returns False, so the model field's own default never applies again. For
    # a required field that is fatal - `sidebar_type` is NOT NULL, so every
    # `res.users` creation in the database starts failing, and because the
    # settings form reads the same empty row back it stays empty and re-saves
    # the same value. One blank save is enough to make it permanent.
    #
    # So an empty value removes the row rather than storing a blank one, which
    # hands the decision back to the field's own default.
    IZA_USER_DEFAULT_FIELDS = ('default_sidebar_type',)

    def set_values(self):
        result = super().set_values()
        self._iza_clear_blank_user_defaults(self.IZA_USER_DEFAULT_FIELDS)
        return result

    def _iza_clear_blank_user_defaults(self, field_names):
        """Drop the global `ir.default` rows that hold no value."""
        for name in field_names:
            if name not in self._fields or self[name]:
                continue
            self.env['ir.default'].sudo()._iza_discard_blank(
                self._fields[name].default_model, name[len('default_'):]
            )

    #----------------------------------------------------------
    # Fields
    #----------------------------------------------------------

    default_sidebar_type = fields.Selection(
        selection=[
            ('invisible', 'Hidden'),
            ('auto', 'Reveal on hover'),
            ('small', 'Icons only'),
            ('large', 'Icons and labels'),
        ],
        string='Default Navigation Rail',
        default='auto',
        default_model='res.users',
    )
