from odoo import fields, models


class HrLeave(models.Model):

    _inherit = 'hr.leave'

    # Relabelled, not redefined. Restating only `string` leaves every other
    # attribute hr_holidays gave these fields in place - the compute, the
    # inverse, the search, the group on the private twin - so nothing about how
    # they behave changes, and a view, filter or export that reads them picks
    # the new label up without being touched.
    #
    # `name` is the one people type into; `private_name` is the stored twin
    # hr_holidays keeps for officers. They are the same text to the reader, so
    # they are renamed together, keeping the "Time Off ..." prefix that told
    # the two apart in the first place.
    name = fields.Char(string="Dependencies")
    private_name = fields.Char(string="Time Off Dependencies")
