from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import is_html_empty

# Google's documented URL scheme for a map centred on a point. The coordinates
# are formatted to the same seven decimals the fields store, so a reading is
# never handed over as `1e-07` - which a map reads as no reading at all.
MAP_URL = 'https://www.google.com/maps/search/?api=1&query=%.7f,%.7f'


class IzaClientVisit(models.Model):
    """One trip out to a client, stamped from the attendance dialog.

    A visit always belongs to a project: the time is read back against the
    project it was spent on, and asking for it up front is the only moment the
    employee reliably knows the answer. It is opened and closed from the same
    dialog they check in and out with, so both stamps come from the same clock
    as the attendance they sit inside.

    A visit only exists inside an attendance - see `_check_attendance` on
    `res.users` - which is what makes "out of office" mean something here: the
    employee is on the clock, away from it.
    """

    _name = 'iza.client.visit'
    _description = 'Client Visit'
    # A visit is a record someone else reads: an officer checking a claim, a
    # manager asking what came of it. The chatter is where that conversation
    # belongs, and the tracked fields below mean a corrected stamp leaves a
    # trace instead of quietly replacing what was there.
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'check_in desc, id desc'

    user_id = fields.Many2one(
        'res.users',
        string="User",
        required=True,
        index=True,
        ondelete='cascade',
        default=lambda self: self.env.user,
    )
    # Stored rather than computed on the fly: the list and the reports group by
    # employee, and a related field that is not stored cannot be grouped.
    employee_id = fields.Many2one(
        'hr.employee',
        string="Employee",
        related='user_id.employee_id',
        store=True,
        index=True,
    )
    project_id = fields.Many2one(
        'project.project',
        string="Project",
        required=True,
        index=True,
        # A project with visits recorded against it is a project with history.
        # Restricting the delete keeps that history from disappearing quietly.
        ondelete='restrict',
        tracking=True,
    )
    check_in = fields.Datetime(
        string="Visit In", required=True, default=fields.Datetime.now, tracking=True
    )
    check_out = fields.Datetime(string="Visit Out", tracking=True)
    duration = fields.Float(
        string="Duration",
        compute='_compute_duration',
        store=True,
        aggregator='sum',
        help="Time between the visit in and the visit out, in hours.",
    )
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company
    )

    # What the visit was for. One of the two has to be filled before the visit
    # can be stamped out - see `has_report` - so that a closed visit is a visit
    # someone can read back, not just two timestamps.
    # No `tracking` on the report: Odoo cannot store an html value in a
    # tracking row - `mail.tracking.value._create_tracking_values` raises for
    # every type outside its list, and html is not on it. The chatter gets the
    # report through `write` below instead.
    notes = fields.Html(string="Visit Report", sanitize=True)
    attachment_ids = fields.Many2many(
        'ir.attachment',
        'iza_client_visit_ir_attachments_rel',
        'visit_id',
        'attachment_id',
        string="Attachments",
        tracking=True,
    )
    has_report = fields.Boolean(
        string="Reported",
        compute='_compute_has_report',
        help="Whether this visit carries a written report or an attachment.",
    )

    # What the trip cost: raised from the Create Expense button, so a claim
    # can be read back against the visit it paid for.
    expense_ids = fields.One2many('hr.expense', 'iza_client_visit_id', string="Expenses")
    expense_count = fields.Integer(compute='_compute_expense_count')

    # Where the employee was when they stamped. Best effort: the browser is
    # free to refuse, and a visit without coordinates is still a valid visit,
    # so these are never required and never block a stamp.
    in_latitude = fields.Float(string="Visit In Latitude", digits=(10, 7), readonly=True)
    in_longitude = fields.Float(string="Visit In Longitude", digits=(10, 7), readonly=True)
    out_latitude = fields.Float(string="Visit Out Latitude", digits=(10, 7), readonly=True)
    out_longitude = fields.Float(string="Visit Out Longitude", digits=(10, 7), readonly=True)

    #----------------------------------------------------------
    # Compute
    #----------------------------------------------------------

    @api.depends('check_in', 'check_out')
    def _compute_duration(self):
        for visit in self:
            if visit.check_in and visit.check_out:
                delta = visit.check_out - visit.check_in
                visit.duration = delta.total_seconds() / 3600.0
            else:
                visit.duration = 0.0

    @api.depends('notes', 'attachment_ids')
    def _compute_has_report(self):
        """Whether the visit has been written up.

        An empty rich text field is rarely an empty string - the editor leaves
        an empty paragraph behind the moment it is focused - so emptiness is
        asked of the markup rather than of the value.
        """
        for visit in self:
            visit.has_report = bool(visit.attachment_ids) or not is_html_empty(visit.notes)

    @api.depends('expense_ids')
    def _compute_expense_count(self):
        for visit in self:
            visit.expense_count = len(visit.expense_ids)

    @api.depends('project_id', 'check_in')
    def _compute_display_name(self):
        for visit in self:
            visit.display_name = '%s - %s' % (
                visit.project_id.display_name or _("Client Visit"),
                fields.Datetime.to_string(visit.check_in) or '',
            )

    #----------------------------------------------------------
    # ORM
    #----------------------------------------------------------

    def write(self, vals):
        """Log the visit report to the chatter as it changes.

        Field tracking would be the obvious way to do this and cannot: a
        tracking row has a column per supported type and none of them holds
        html. Posting the report itself rather than a "was changed" line keeps
        the history readable - the point of the report is its content, and a
        note saying it changed would send every reader to the field to find out
        what it now says.
        """
        reports_before = (
            {visit.id: visit.notes for visit in self} if 'notes' in vals else {}
        )
        result = super().write(vals)
        for visit in self.filtered(lambda v: 'notes' in vals):
            if visit.notes != reports_before.get(visit.id):
                visit._log_visit_report()
        return result

    def _log_visit_report(self):
        """Post the report as it now reads, under the author who wrote it."""
        self.ensure_one()
        heading = Markup('<p><b>%s</b></p>') % _("Visit report")
        # The field is sanitised on write, so it is already safe to render;
        # wrapping it keeps it from being escaped a second time on the way out.
        body = heading + Markup(self.notes or '')
        self.message_post(body=body)

    #----------------------------------------------------------
    # Actions
    #----------------------------------------------------------

    def action_view_map(self):
        """Open one of the two stamps on a map.

        Which stamp is asked for travels in the button's context, so the two
        buttons on the form share a method rather than being the same code
        twice under different field names.
        """
        self.ensure_one()
        if self.env.context.get('iza_map_point') == 'out':
            latitude, longitude = self.out_latitude, self.out_longitude
        else:
            latitude, longitude = self.in_latitude, self.in_longitude
        # Nothing captured reads as a pair of zeroes, which is a real place in
        # the Gulf of Guinea rather than a missing reading. The buttons are
        # already hidden in that case; this is the answer if one is reached
        # another way.
        if not latitude and not longitude:
            raise UserError(_("No location was recorded for this stamp."))
        return {
            'type': 'ir.actions.act_url',
            'url': MAP_URL % (latitude, longitude),
            'target': 'new',
        }

    def action_create_expense(self):
        """Open the expense wizard for this visit."""
        self.ensure_one()
        if not self.employee_id:
            raise UserError(_(
                "%s has no employee, so there is nobody to file the expense for.",
                self.user_id.display_name,
            ))
        return {
            'type': 'ir.actions.act_window',
            'name': _("Create Expense"),
            'res_model': 'iza.client.visit.expense',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_visit_id': self.id},
        }

    def action_view_expenses(self):
        self.ensure_one()
        # A plain list rather than hr_expense's "all expenses" action, which
        # is the Expenses Analysis report and opens on a graph.
        action = {
            'type': 'ir.actions.act_window',
            'name': _("Expenses"),
            'res_model': 'hr.expense',
            'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('iza_client_visit_id', '=', self.id)],
            # New expenses for a visit come from its Create Expense button,
            # which reports and submits them; one made here would do neither.
            'context': {'create': False},
        }
        if self.expense_count == 1:
            action.update({'view_mode': 'form', 'views': [(False, 'form')], 'res_id': self.expense_ids.id})
        return action

    #----------------------------------------------------------
    # Constraints
    #----------------------------------------------------------

    @api.constrains('check_in', 'check_out')
    def _check_order(self):
        for visit in self:
            if visit.check_out and visit.check_out < visit.check_in:
                raise ValidationError(
                    _("A client visit cannot end before it started.")
                )

    @api.constrains('user_id', 'check_out')
    def _check_single_open_visit(self):
        """At most one visit in progress per person.

        Without this, a forgotten visit out turns every later stamp into a
        second open visit and the dialog can no longer say which one to close.
        `sudo` because the clash may well be a record the current user is not
        allowed to see - an officer stamping on someone else's behalf - and a
        collision they cannot see is still a collision.
        """
        for visit in self:
            if visit.check_out:
                continue
            clash = self.sudo().search_count([
                ('user_id', '=', visit.user_id.id),
                ('check_out', '=', False),
                ('id', '!=', visit.id),
            ])
            if clash:
                raise ValidationError(_(
                    "%s already has a client visit in progress. Close it "
                    "before starting another one.",
                    visit.user_id.display_name,
                ))
