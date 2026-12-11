from odoo import models, fields


class ResUsers(models.Model):

    _inherit = 'res.users'

    #----------------------------------------------------------
    # Properties
    #----------------------------------------------------------

    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + [
            'theme_appearance',
            'theme_density',
        ]

    @property
    def SELF_WRITEABLE_FIELDS(self):
        return super().SELF_WRITEABLE_FIELDS + [
            'theme_appearance',
            'theme_density',
        ]

    #----------------------------------------------------------
    # Fields
    #----------------------------------------------------------

    theme_appearance = fields.Selection(
        selection=[
            ('system', 'System'),
            ('light', 'Light'),
            ('dark', 'Dark'),
        ],
        string='Appearance',
        default='system',
        required=True,
        help=(
            'Color scheme of the backend. "System" follows the appearance '
            'setting of the operating system.'
        ),
    )

    theme_density = fields.Selection(
        selection=[
            ('comfortable', 'Comfortable'),
            ('compact', 'Compact'),
        ],
        string='Display Density',
        default='comfortable',
        required=True,
        help=(
            'Compact reduces row heights and paddings to fit more records '
            'on screen.'
        ),
    )
