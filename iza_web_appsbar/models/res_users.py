from odoo import fields, models


class ResUsers(models.Model):
    
    _inherit = 'res.users'
    
    #----------------------------------------------------------
    # Properties
    #----------------------------------------------------------
    
    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + [
            'sidebar_type',
        ]

    @property
    def SELF_WRITEABLE_FIELDS(self):
        return super().SELF_WRITEABLE_FIELDS + [
            'sidebar_type',
        ]

    #----------------------------------------------------------
    # Fields
    #----------------------------------------------------------
    
    sidebar_type = fields.Selection(
        selection=[
            ('invisible', 'Hidden'),
            ('auto', 'Reveal on hover'),
            ('small', 'Icons only'),
            ('large', 'Icons and labels'),
        ],
        string="Navigation Rail",
        default='auto',
        required=True,
        help=(
            'How the application rail beside the main content behaves. '
            'Hidden: no rail, applications are reached from the apps grid. '
            'Reveal on hover: the rail stays out of the way and slides in '
            'when the pointer reaches the left edge, so the content keeps the '
            'full width. Icons only and Icons and labels keep the rail always '
            'visible; it can still be collapsed from the rail itself.'
        ),
    )
