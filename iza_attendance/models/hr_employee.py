import calendar
import operator
from datetime import date

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_time

OPERATORS = {
    '=': operator.eq,
    '!=': operator.ne,
    '<': operator.lt,
    '<=': operator.le,
    '>': operator.gt,
    '>=': operator.ge,
}


class IzaEmployeeClientVisitMixin(models.AbstractModel):

    # Shared by `hr.employee` and `hr.employee.public`: anyone without HR
    # rights reads `hr.employee.public`, a separate model with its own kanban,
    # so fields put on `hr.employee` alone would leave the pin invisible to
    # exactly the people the card is mostly read by. Odoo 19 dropped the
    # `hr.employee.base` both models used to inherit, so this mixin takes its
    # place: a single definition covers the two of them and the two kanbans
    # cannot drift apart on which fields exist.
    _name = 'iza.employee.client.visit.mixin'
    _description = 'Employee Client Visit Status'

    #----------------------------------------------------------
    # Client visits
    #----------------------------------------------------------

    # Two plain fields rather than the visit itself. A many2one would be the
    # obvious shape, but the card is read by everyone and the visit is not:
    # putting the record on the employee would have the kanban resolve its
    # display name for people the record rules keep it from, and fail. A flag
    # and a sentence carry everything the card shows and nothing it does not.
    iza_on_client_visit = fields.Boolean(
        string="Out at a Client",
        compute='_compute_iza_client_visit',
        help="Whether this employee has stamped into a client visit and not yet out of it.",
    )
    iza_client_visit_label = fields.Char(
        string="Client Visit",
        compute='_compute_iza_client_visit',
    )

    @api.depends_context('uid')
    def _compute_iza_client_visit(self):
        """Who is out at a client right now, for the employee kanban.

        Being out is public, the same way presence already is - a card that
        looked identical whether someone was at their desk or at a client
        would not be worth putting on the card at all. So the open visits are
        found in `sudo`.

        What they are out *for* is not public. Rather than asking the server
        once per employee whether this reader may see this visit, the readable
        ones are fetched in a second search under the caller's own rights; a
        visit outside that set still marks the employee, it just does not name
        the project.

        Both searches are made once for the whole recordset - a kanban page is
        thirty cards, and this is two queries rather than sixty.
        """
        Visit = self.env['iza.client.visit']
        users = self.user_id
        open_visits = Visit.browse()
        if users:
            open_visits = Visit.sudo().search([
                ('user_id', 'in', users.ids),
                ('check_out', '=', False),
            ])
        by_user = {visit.user_id.id: visit for visit in open_visits}
        readable = set(Visit.search([('id', 'in', open_visits.ids)]).ids)

        for employee in self:
            visit = by_user.get(employee.user_id.id)
            employee.iza_on_client_visit = bool(visit)
            if not visit:
                employee.iza_client_visit_label = False
                continue
            since = format_time(
                self.env, visit.check_in, tz=self.env.user.tz or 'UTC', time_format='short'
            )
            if visit.id in readable:
                employee.iza_client_visit_label = _(
                    "Out at a client: %(project)s, since %(time)s",
                    project=visit.project_id.display_name,
                    time=since,
                )
            else:
                employee.iza_client_visit_label = _(
                    "Out at a client since %(time)s", time=since
                )


class HrEmployeePublic(models.Model):

    _name = 'hr.employee.public'
    _inherit = ['hr.employee.public', 'iza.employee.client.visit.mixin']


def _birthday_in_year(birthday, year):
    """The birthday as it falls in `year`. Someone born on 29 February
    celebrates on the 28th in years that do not have one."""
    if birthday.month == 2 and birthday.day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return birthday.replace(year=year)


class HrEmployee(models.Model):

    # The birthdays are `hr.employee` alone: the date of birth is an HR
    # officer's field there, and `hr.employee.public` has no birthday to work
    # from.
    _name = 'hr.employee'
    _inherit = ['hr.employee', 'iza.employee.client.visit.mixin']

    #----------------------------------------------------------
    # Birthdays
    #----------------------------------------------------------

    # Month and day are stored apart from the year so the list can be grouped
    # by month and sorted in calendar order whatever year people were born in.
    # Zero padded, so they sort as text in the same order as numbers.
    iza_birthday_month = fields.Selection(
        [('%02d' % month, calendar.month_name[month]) for month in range(1, 13)],
        string="Birthday Month",
        compute='_compute_iza_birthday_parts', store=True, groups='hr.group_hr_user')
    iza_birthday_day = fields.Integer(
        string="Birthday Day",
        compute='_compute_iza_birthday_parts', store=True, groups='hr.group_hr_user')

    # Relative to today, so never stored.
    iza_next_birthday = fields.Date(
        string="Next Birthday",
        compute='_compute_iza_next_birthday', groups='hr.group_hr_user')
    iza_days_to_birthday = fields.Integer(
        string="Days to Birthday",
        compute='_compute_iza_next_birthday', search='_search_iza_days_to_birthday',
        groups='hr.group_hr_user')
    iza_birthday_age = fields.Integer(
        string="Turning",
        compute='_compute_iza_next_birthday', groups='hr.group_hr_user')

    @api.depends('birthday')
    def _compute_iza_birthday_parts(self):
        for employee in self:
            birthday = employee.birthday
            employee.iza_birthday_month = birthday and '%02d' % birthday.month
            employee.iza_birthday_day = birthday and birthday.day

    @api.depends('birthday')
    @api.depends_context('tz')
    def _compute_iza_next_birthday(self):
        today = fields.Date.context_today(self)
        for employee in self:
            birthday = employee.birthday
            if not birthday:
                employee.iza_next_birthday = False
                employee.iza_days_to_birthday = 0
                employee.iza_birthday_age = 0
                continue
            upcoming = _birthday_in_year(birthday, today.year)
            if upcoming < today:
                upcoming = _birthday_in_year(birthday, today.year + 1)
            employee.iza_next_birthday = upcoming
            employee.iza_days_to_birthday = (upcoming - today).days
            employee.iza_birthday_age = upcoming.year - birthday.year

    def _search_iza_days_to_birthday(self, operator, value):
        if operator not in OPERATORS or not isinstance(value, int):
            raise UserError(_("Days to Birthday can only be compared to a number."))
        employees = self.search([('birthday', '!=', False)])
        compare = OPERATORS[operator]
        return [('id', 'in', employees.filtered(
            lambda employee: compare(employee.iza_days_to_birthday, value)).ids)]
