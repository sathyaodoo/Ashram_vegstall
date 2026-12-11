from odoo import models, fields


class ResCompany(models.Model):
    
    _inherit = 'res.company'
    
    #----------------------------------------------------------
    # Fields
    #----------------------------------------------------------
    
    favicon = fields.Binary(
        string="Company Favicon", 
        attachment=True
    )
    
    background_image = fields.Binary(
        string='Apps Menu Background Image',
        attachment=True
    )

    login_background = fields.Binary(
        string='Sign-in Background',
        attachment=True,
        help='The image behind the sign-in panel. Falls back to the Apps Menu '
             'background when empty, and to a gradient built from the brand '
             'colors when neither is set.',
    )

    # Shown under the company name on the sign-in page. Deliberately empty by
    # default - nothing invented on anyone's behalf; leave it unset and the
    # panel shows the logo and the company name alone.
    login_tagline = fields.Char(
        string='Sign-in Tagline',
        translate=True,
        help='One short line shown beside the sign-in form, under the company '
             'name. Left empty, the panel shows just the logo and the name.',
    )
