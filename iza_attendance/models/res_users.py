from datetime import timedelta

import pytz

from odoo import _, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_time

# How many of the blocking tasks the dialog lists by name. The rest are
# summarised as a count, so an employee with a long backlog does not get a
# dialog taller than the screen.
TASK_PREVIEW_LIMIT = 5

# What makes a stage an "in progress" one. Matched against the stage shown in
# the task's status bar, not against the `state` button beside the title: the
# two move independently, and it is the status bar the team actually drives.
# Stage names are free text per project, so this matches loosely enough to
# cover "In progress", "In Progress" and the like.
IN_PROGRESS_STAGE = 'progress'

# How many days past today the birthday banner looks ahead.
BIRTHDAY_DAYS = 7


class ResUsers(models.Model):

    _inherit = 'res.users'

    #----------------------------------------------------------
    # Attendance
    #----------------------------------------------------------

    def iza_attendance_tasks_in_progress(self):
        """The caller's project tasks still sitting in an In Progress stage.

        Read from the status bar (`stage_id`) alone. The `state` button next
        to the task title stays on In Progress long after the stage has moved
        to Done, so holding a check out on it kept refusing people who had
        already closed their work.

        Limited to the tasks assigned to the caller - nobody is held back by
        work that is not theirs to close. It always answers for the current
        user, never for the records in `self`, so one employee cannot inspect
        another's workload through it.
        """
        domain = [
            ('user_ids', 'in', self.env.user.ids),
            ('stage_id.name', 'ilike', IN_PROGRESS_STAGE),
        ]
        Task = self.env['project.task']
        # Record rules already hide the projects the user may not see, so the
        # count is the count of what they can actually act on.
        records = Task.search_read(
            domain, ['display_name', 'project_id'], limit=TASK_PREVIEW_LIMIT
        )
        count = len(records)
        if count == TASK_PREVIEW_LIMIT:
            count = Task.search_count(domain)
        return {
            'count': count,
            'tasks': [
                {
                    'id': record['id'],
                    'name': record['display_name'],
                    'project': record['project_id'] and record['project_id'][1] or '',
                }
                for record in records
            ],
        }

    def iza_attendance_checkout_blockers(self):
        """Everything standing between the caller and their check out.

        One call rather than one per rule: the dialog asks on every attempt,
        and two round trips would let the second answer describe a state the
        first no longer matches.
        """
        return {
            'tasks': self.iza_attendance_tasks_in_progress(),
            'visit': self._iza_open_client_visit_data(),
        }

    def _iza_attendance_is_checked_in(self):
        """Whether the caller is on the clock right now.

        Read from the employee rather than from the browser: the dialog knows
        what it rendered, which is not the same as what is true by the time the
        click arrives.
        """
        employee = self.env.user.employee_id
        return bool(employee) and employee.attendance_state == 'checked_in'

    #----------------------------------------------------------
    # HR banners
    #----------------------------------------------------------

    def iza_attendance_hr_banners(self):
        """Everything the HR banners in the check-in dialog show, in one call.

        Employees Administrators only (Settings / Users / Human Resources /
        Employees: Administrator); everyone else, officers included, gets
        empty lists and no banners. Like the other dialog calls it answers for
        the current user, never for the records in `self`.
        """
        if not self.env.user.has_group('hr.group_hr_manager'):
            return {'birthdays': [], 'leaves': [], 'canOpenLeaves': False}
        return {
            'birthdays': self._iza_birthdays_data(),
            'leaves': self._iza_leaves_today_data(),
            # The banner reads time off in `sudo`, the Time Off app does not:
            # the link to it is only offered to those it would open for.
            'canOpenLeaves': self.env.user.has_group('hr_holidays.group_hr_holidays_user'),
        }

    def _iza_leaves_today_data(self):
        """Approved time off overlapping today, as the caller's clock reads
        it, by employee name.

        Read in `sudo`: being an Employees Administrator does not make someone
        a Time Off officer, and who is away today is exactly what the banner is
        for. Only the name, the type and the dates leave the server.
        """
        day_start = self._iza_start_of_today()
        day_end = day_start + timedelta(days=1)
        leaves = self.env['hr.leave'].sudo().search([
            ('state', '=', 'validate'),
            ('date_from', '<', day_end),
            ('date_to', '>', day_start),
            ('employee_id.company_id', 'in', self.env.companies.ids),
        ]).sorted(lambda leave: leave.employee_id.name)
        return [
            {
                'id': leave.id,
                'employee': leave.employee_id.name,
                'type': leave.holiday_status_id.name,
                'date_to': fields.Date.to_string(leave.request_date_to),
                # The part of the day they are away for, when it is not all
                # of it: "Morning", "Afternoon", or the hours.
                'partial': self._iza_leave_partial_label(leave),
            }
            for leave in leaves
        ]

    def _iza_leave_partial_label(self, leave):
        if leave.request_unit_half:
            return _("Morning") if leave.request_date_from_period == 'am' else _("Afternoon")
        if leave.request_unit_hours:
            tz = self.env.user.tz or 'UTC'
            return "%s - %s" % (
                format_time(self.env, leave.date_from, tz=tz, time_format='short'),
                format_time(self.env, leave.date_to, tz=tz, time_format='short'),
            )
        return False

    def _iza_birthdays_data(self):
        """Employees whose birthday is today or in the next week, soonest
        first."""
        employees = self.env['hr.employee'].search([
            ('birthday', '!=', False),
            ('iza_days_to_birthday', '<=', BIRTHDAY_DAYS),
        ]).sorted(lambda employee: (employee.iza_days_to_birthday, employee.name))
        return [
            {
                'id': employee.id,
                'name': employee.name,
                'next_birthday': fields.Date.to_string(employee.iza_next_birthday),
                'days': employee.iza_days_to_birthday,
                'age': employee.iza_birthday_age,
            }
            for employee in employees
        ]

    #----------------------------------------------------------
    # Client visits
    #----------------------------------------------------------

    def _iza_start_of_today(self):
        """Midnight this morning, as the caller's clock reads it, in UTC.

        Stored datetimes are UTC, so a plain `start_of(now)` would cut the day
        at a boundary nobody outside UTC recognises - for India that is half
        past five in the morning, which hides every visit made before it.
        """
        local_now = fields.Datetime.context_timestamp(self, fields.Datetime.now())
        day_start = fields.Datetime.start_of(local_now, 'day')
        return day_start.astimezone(pytz.utc).replace(tzinfo=None)

    def _iza_open_client_visit(self):
        """The caller's visit in progress, or an empty recordset."""
        return self.env['iza.client.visit'].search([
            ('user_id', '=', self.env.user.id),
            ('check_out', '=', False),
        ], limit=1)

    def _iza_open_client_visit_data(self):
        """The open visit as the dialog needs it, or False when there is none."""
        visit = self._iza_open_client_visit()
        if not visit:
            return False
        return {
            'id': visit.id,
            'project': visit.project_id.display_name,
            'check_in': fields.Datetime.to_string(visit.check_in),
            # Drives both the hint and the disabled Visit out button, so the
            # dialog can say what is missing before the click rather than after.
            'has_report': visit.has_report,
        }

    def iza_client_visit_state(self):
        """Everything the Client Visit tab renders in one call.

        `checked_in` travels with it because the tab is gated on the
        attendance, and the dialog should refuse on the same fact the server
        will refuse on rather than on its own copy of it.
        """
        today = self.env['iza.client.visit'].search([
            ('user_id', '=', self.env.user.id),
            ('check_in', '>=', self._iza_start_of_today()),
            ('check_out', '!=', False),
        ])
        # The project itself is not sent: the tab picks it with the same
        # autocomplete a many2one uses on a form, which searches on demand and
        # applies the record rules as it goes. Shipping every project the user
        # can see made opening the tab cost more the larger the database got,
        # for a list they only ever take one line from.
        return {
            'checkedIn': self._iza_attendance_is_checked_in(),
            'open': self._iza_open_client_visit_data(),
            'today': [
                {
                    'id': visit.id,
                    'project': visit.project_id.display_name,
                    'check_in': fields.Datetime.to_string(visit.check_in),
                    'check_out': fields.Datetime.to_string(visit.check_out),
                    'duration': visit.duration,
                }
                for visit in today
            ],
        }

    def iza_client_visit_in(self, project_id, latitude=None, longitude=None):
        """Open a visit on `project_id`.

        Both refusals are raised here rather than only disabled in the dialog:
        the button is the courtesy, this is the rule. A visit outside an
        attendance would record someone as out at a client while they are, as
        far as the system knows, not working at all.
        """
        if not self._iza_attendance_is_checked_in():
            raise UserError(_(
                "Check in first. A client visit is recorded inside your "
                "attendance, so there has to be one to record it in."
            ))
        if not project_id:
            raise UserError(_("Pick the project you are visiting the client for."))
        if self._iza_open_client_visit():
            raise UserError(_(
                "You already have a client visit in progress. Close it before "
                "starting another one."
            ))
        self.env['iza.client.visit'].create({
            'user_id': self.env.user.id,
            'project_id': int(project_id),
            'check_in': fields.Datetime.now(),
            'in_latitude': latitude or 0.0,
            'in_longitude': longitude or 0.0,
        })
        return self.iza_client_visit_state()

    def iza_client_visit_out(self, latitude=None, longitude=None):
        """Close the visit in progress.

        A visit cannot be stamped out until it has been written up: either a
        report or an attachment, whichever suits what happened at the client.
        Asked for here, at the one moment the employee still remembers it -
        afterwards the visit is two timestamps nobody can account for.
        """
        visit = self._iza_open_client_visit()
        if not visit:
            raise UserError(_("There is no client visit to close."))
        if not visit.has_report:
            raise UserError(_(
                "Write up the visit before you stamp out of it. Open the visit "
                "record and fill in the report, or attach a file to it."
            ))
        visit.write({
            'check_out': fields.Datetime.now(),
            'out_latitude': latitude or 0.0,
            'out_longitude': longitude or 0.0,
        })
        return self.iza_client_visit_state()
