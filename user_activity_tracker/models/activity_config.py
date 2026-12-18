import pytz
from datetime import datetime, timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class UserActivityConfig(models.Model):
    _name = "user.activity.config"
    _description = "User Activity Tracker Configuration"

    name = fields.Char(required=True, default="Activity Settings")
    active = fields.Boolean(default=True)
    idle_timeout_minutes = fields.Integer(
        string="Idle Timeout (Minutes)",
        default=5,
        required=True,
        help="If no active heartbeat is received for this many minutes, the next activity starts a new session. Tracking is global: the first active configuration decides this value.",
    )
    report_timezone = fields.Selection(
        selection=lambda self: [(tz, tz) for tz in pytz.all_timezones],
        string="Report Timezone",
        default="Asia/Kolkata",
        required=True,
        help="Used internally to decide the report date and scheduled send time.",
    )

    # Kept as technical fields so upgrades from v5 preserve the configured time.
    report_hour = fields.Integer(default=20, required=True)
    report_minute = fields.Integer(default=0, required=True)
    report_time = fields.Float(
        string="Daily Report Time",
        compute="_compute_report_time",
        inverse="_inverse_report_time",
        store=True,
        help="Time at which the automatic report becomes eligible to send.",
    )

    report_mode = fields.Selection(
        [
            ("today", "Today's Record"),
            ("yesterday", "Yesterday's Record"),
            ("custom", "Custom Date & Time"),
        ],
        string="Report Record",
        default="today",
        required=True,
        help="Today: the current day. Yesterday: the previous full day. "
             "Custom: a chosen date and time range (sent once).",
    )
    report_date = fields.Date(
        string="Report Date",
        help="Activity date to email in Custom mode.",
    )
    report_time_from = fields.Float(
        string="Report Time From",
        default=0.0,
        help="Start of the time window. Used only in Custom mode.",
    )
    report_time_to = fields.Float(
        string="Report Time To",
        default=23.9833333333,
        help="End of the time window. Used only in Custom mode.",
    )

    report_company_ids = fields.Many2many(
        "res.company",
        string="Companies in Report",
        help="Companies included in the email/PDF. Leave empty to include every company in the database.",
    )

    recipient_emails = fields.Char(
        string="Report Recipients",
        help="Comma- or semicolon-separated email addresses.",
    )
    sender_email = fields.Char(
        string="Sender Email",
        help="Optional. If empty, Odoo uses the current/company email where possible.",
    )
    last_report_date = fields.Date(
        string="Last Automatic Email Sent On",
        readonly=True,
        copy=False,
        help="Calendar date on which the scheduler last sent a report.",
    )
    last_attempt_at = fields.Datetime(
        string="Last Send Attempt",
        readonly=True,
        copy=False,
        help="When the scheduler last tried to send this report (used to stop mail floods).",
    )
    last_attempt_data_date = fields.Date(string="Last Attempt Data Date", readonly=True, copy=False)
    failed_attempts = fields.Integer(
        string="Failed Attempts",
        readonly=True,
        copy=False,
        help="Consecutive failed automatic sends for the current report date. "
             "After 3 the scheduler stops; fix the mail server and use 'Send Report Now'.",
    )
    last_sent_data_date = fields.Date(
        string="Last Automatic Report Data Date",
        readonly=True,
        copy=False,
        help="Activity date contained in the last automatically sent report.",
    )

    @api.depends("report_hour", "report_minute")
    def _compute_report_time(self):
        for rec in self:
            rec.report_time = (rec.report_hour or 0) + ((rec.report_minute or 0) / 60.0)

    def _inverse_report_time(self):
        for rec in self:
            value = rec.report_time or 0.0
            total_minutes = int(round(value * 60.0))
            if total_minutes < 0 or total_minutes >= 24 * 60:
                raise ValidationError(_("Daily Report Time must be between 00:00 and 23:59."))
            rec.report_hour = total_minutes // 60
            rec.report_minute = total_minutes % 60

    @api.constrains("idle_timeout_minutes")
    def _check_idle_timeout(self):
        for rec in self:
            if rec.idle_timeout_minutes < 1 or rec.idle_timeout_minutes > 240:
                raise ValidationError(_("Idle timeout must be between 1 and 240 minutes."))

    @api.constrains("report_hour", "report_minute")
    def _check_report_hour(self):
        for rec in self:
            if rec.report_hour < 0 or rec.report_hour > 23:
                raise ValidationError(_("Report hour must be between 0 and 23."))
            if rec.report_minute < 0 or rec.report_minute > 59:
                raise ValidationError(_("Report minute must be between 0 and 59."))

    @api.constrains("report_mode", "report_date", "report_timezone")
    def _check_selected_report_date(self):
        for rec in self:
            if rec.report_mode != "custom":
                continue
            if not rec.report_date:
                raise ValidationError(_("Please select a Report Date for Custom Date & Time."))
            tz = pytz.timezone(rec.report_timezone or "UTC")
            today = datetime.now(pytz.UTC).astimezone(tz).date()
            if rec.report_date > today:
                raise ValidationError(_("Report Date cannot be in the future."))

    @api.constrains("report_mode", "report_time_from", "report_time_to")
    def _check_report_time_range(self):
        for rec in self:
            if rec.report_mode != "custom":
                continue
            start = rec.report_time_from or 0.0
            end = rec.report_time_to or 0.0
            if start < 0.0 or start >= 24.0:
                raise ValidationError(_("Report Time From must be between 00:00 and 23:59."))
            if end < 0.0 or end >= 24.0:
                raise ValidationError(_("Report Time To must be between 00:00 and 23:59."))
            if start >= end:
                raise ValidationError(_("Report Time From must be earlier than Report Time To."))

    def _get_report_time_minutes(self):
        self.ensure_one()
        if self.report_mode != "custom":
            return 0, 24 * 60
        start_minutes = int(round((self.report_time_from or 0.0) * 60.0))
        end_minutes = int(round((self.report_time_to or 0.0) * 60.0))
        start_minutes = max(0, min(start_minutes, (24 * 60) - 1))
        end_minutes = max(1, min(end_minutes, (24 * 60) - 1))
        if start_minutes >= end_minutes:
            raise UserError(_("Report Time From must be earlier than Report Time To."))
        return start_minutes, end_minutes

    @api.model
    def get_config(self):
        config = self.sudo().search([("active", "=", True)], order="id", limit=1)
        if not config:
            config = self.sudo().create({
                "name": "Activity Settings",
                "idle_timeout_minutes": 5,
                "report_timezone": "Asia/Kolkata",
                "report_hour": 20,
                "report_minute": 0,
                "report_mode": "today",
                "report_time_from": 0.0,
                "report_time_to": 23.9833333333,
            })
        return config

    def _get_target_report_date(self):
        self.ensure_one()
        report_model = self.env["user.activity.daily"].sudo()
        today = report_model._today_in_config_timezone(self)
        if self.report_mode == "today":
            return today
        if self.report_mode == "yesterday":
            return today - timedelta(days=1)
        if not self.report_date:
            raise UserError(_("Please select a Report Date first."))
        if self.report_date > today:
            raise UserError(_("Report Date cannot be in the future."))
        return self.report_date

    def action_refresh_report(self):
        self.ensure_one()
        report = self.env["user.activity.daily"].sudo()
        report_date = self._get_target_report_date()
        report.generate_daily_summary(report_date=report_date, config=self)
        if self.report_mode != "custom":
            message = _("Activity summary refreshed for %s.") % report_date.strftime("%d %b %Y")
        else:
            message = _("Activity summary refreshed for %s. Email/PDF will use the selected time range.") % report_date.strftime("%d %b %Y")
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("User Activity"),
                "message": message,
                "type": "success",
                "sticky": False,
            },
        }

    # Backward-compatible method name from earlier versions.
    def action_refresh_today(self):
        return self.action_refresh_report()

    def action_download_pdf(self):
        """Download the PDF using the same date/time settings as the email."""
        self.ensure_one()
        report_date = self._get_target_report_date()
        return self.env.ref(
            "user_activity_tracker.action_report_user_activity"
        ).report_action(self, data={"report_date": fields.Date.to_string(report_date)})

    def action_send_report_now(self):
        self.ensure_one()
        if not (self.recipient_emails or "").strip():
            raise UserError(_("Please configure at least one report recipient first."))

        report = self.env["user.activity.daily"].sudo()
        report_date = self._get_target_report_date()
        report.generate_daily_summary(report_date=report_date, config=self)
        result = report.send_daily_email(report_date=report_date, config=self)

        if not result.get("success"):
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("User Activity - Email Failed"),
                    "message": result.get("reason") or _("The report email could not be sent."),
                    "type": "danger",
                    "sticky": True,
                },
            }

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("User Activity"),
                "message": _("Report for %s sent successfully with PDF attachment.") % report_date.strftime("%d %b %Y"),
                "type": "success",
                "sticky": False,
            },
        }
