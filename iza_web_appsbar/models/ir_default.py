from odoo import models


class IrDefault(models.Model):

    _inherit = 'ir.default'

    def _iza_discard_blank(self, model_name, field_name):
        """Remove a global default that stores no value.

        `res.config.settings` writes an `ir.default` for every `default_*`
        field on the general settings form, empty ones included. An empty row
        is worse than no row: `default_get` finds it and returns False, so the
        field's own default is never reached again.

        Only the global row is touched - the one `set_values` writes, with no
        user, company or condition. A default somebody set deliberately for one
        company or one user is theirs, and is left alone.
        """
        field = self.env['ir.model.fields']._get(model_name, field_name)
        if not field:
            return False
        blank = self.sudo().search([
            ('field_id', '=', field.id),
            ('user_id', '=', False),
            ('company_id', '=', False),
            ('condition', '=', False),
        ]).filtered(lambda record: not record.json_value or
                    record.json_value in ('false', 'null', '""'))
        if blank:
            blank.unlink()
        return bool(blank)
