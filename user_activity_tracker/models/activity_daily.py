import logging
from datetime import datetime, time, timedelta

import pytz
from markupsafe import escape

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class UserActivityDaily(models.Model):
    _name = "user.activity.daily"
    _description = "Daily User Activity"

    MAX_SEND_ATTEMPTS = 3
    SEND_RETRY_GAP = timedelta(minutes=30)
    _order = "date desc, user_id"
    _rec_name = "user_id"

    date = fields.Date(required=True, index=True)
    user_id = fields.Many2one("res.users", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", required=True, index=True, ondelete="cascade")
    first_login = fields.Datetime()
    last_activity = fields.Datetime()
    active_seconds = fields.Integer(default=0)
    active_hours = fields.Float(compute="_compute_active_hours", string="Active Hours")
    session_count = fields.Integer(default=0)

    _sql_constraints = [
        (
            "date_user_company_unique",
            "unique(date, user_id, company_id)",
            "A daily activity record already exists for this user, company and date.",
        ),
    ]

    @api.depends("active_seconds")
    def _compute_active_hours(self):
        for rec in self:
            rec.active_hours = (rec.active_seconds or 0) / 3600.0

    @api.model
    def _today_in_config_timezone(self, config=None):
        config = config or self.env["user.activity.config"].sudo().get_config()
        tz = pytz.timezone(config.report_timezone or "UTC")
        return datetime.now(pytz.UTC).astimezone(tz).date()

    @api.model
    def _utc_bounds_for_date(self, report_date, config):
        tz = pytz.timezone(config.report_timezone or "UTC")
        start_local = tz.localize(datetime.combine(report_date, time.min))
        end_local = tz.localize(datetime.combine(report_date + timedelta(days=1), time.min))
        start_utc = start_local.astimezone(pytz.UTC).replace(tzinfo=None)
        end_utc = end_local.astimezone(pytz.UTC).replace(tzinfo=None)
        return start_utc, end_utc

    @api.model
    def _report_window_utc(self, report_date, config):
        """Return UTC-naive start/end bounds for the email/PDF report window."""
        if config.report_mode != "custom":
            start_utc, end_utc = self._utc_bounds_for_date(report_date, config)
            return start_utc, end_utc, False

        start_minutes, end_minutes = config._get_report_time_minutes()
        tz = pytz.timezone(config.report_timezone or "UTC")
        day_start = datetime.combine(report_date, time.min)
        start_local = tz.localize(day_start + timedelta(minutes=start_minutes))
        end_local = tz.localize(day_start + timedelta(minutes=end_minutes))
        start_utc = start_local.astimezone(pytz.UTC).replace(tzinfo=None)
        end_utc = end_local.astimezone(pytz.UTC).replace(tzinfo=None)
        range_label = "%s - %s" % (
            start_local.strftime("%I:%M %p"),
            end_local.strftime("%I:%M %p"),
        )
        return start_utc, end_utc, range_label

    @api.model
    def _build_report_rows(self, report_date, config):
        """
        Build email/PDF rows directly from raw sessions.

        Today/Yesterday modes use a whole local day. Custom mode uses the selected
        Report Time From/To window. For a session that crosses a window boundary,
        active seconds are allocated proportionally to the overlapping portion.
        """
        start_utc, end_utc, range_label = self._report_window_utc(report_date, config)

        sessions = self.env["user.activity.session"].sudo().search([
            ("login_at", "<", end_utc),
            ("last_activity_at", ">", start_utc),
        ], order="user_id, login_at")

        grouped = {}
        for session in sessions:
            raw_start = session.login_at
            raw_end = session.last_activity_at or session.login_at
            if not raw_start or not raw_end or raw_end <= start_utc or raw_start >= end_utc:
                continue

            clipped_start = max(raw_start, start_utc)
            clipped_end = min(raw_end, end_utc)
            if clipped_end <= clipped_start:
                continue

            full_span = max(1, int((raw_end - raw_start).total_seconds()))
            overlap_span = max(0, int((clipped_end - clipped_start).total_seconds()))
            session_active = max(0, int(session.active_seconds or 0))

            if clipped_start == raw_start and clipped_end == raw_end:
                overlap_active = session_active
            else:
                overlap_active = int(round(session_active * (overlap_span / full_span)))
                overlap_active = min(overlap_active, overlap_span)

            key = (session.user_id.id, session.company_id.id)
            bucket = grouped.setdefault(key, {
                "user_id": session.user_id.id,
                "company_id": session.company_id.id,
                "user": session.user_id.name or "",
                "company": session.company_id.name or "",
                "first_login": clipped_start,
                "last_activity": clipped_end,
                "active_seconds": 0,
                "session_count": 0,
            })
            bucket["first_login"] = min(bucket["first_login"], clipped_start)
            bucket["last_activity"] = max(bucket["last_activity"], clipped_end)
            bucket["active_seconds"] += overlap_active
            bucket["session_count"] += 1

        rows = list(grouped.values())
        rows.sort(key=lambda x: (x["company"].lower(), x["user"].lower()))
        return rows, range_label

    @api.model
    def _get_report_companies(self, config):
        """Companies shown in the report (all of them unless the config limits it)."""
        companies = self.env["res.company"].sudo().search([])
        selected = config.report_company_ids
        if selected:
            companies = companies.filtered(lambda c: c in selected)
        return companies

    @api.model
    def _build_company_reports(self, report_date, config):
        """
        One block per company, used by BOTH the email and the PDF.

        Every block holds: the active-user rows (User, Active Time, First Login,
        Last Activity, Sessions), the company's inactive users and the total.
        """
        rows, range_label = self._build_report_rows(report_date, config)
        rows_by_company = {}
        for row in rows:
            rows_by_company.setdefault(row["company_id"], []).append(row)

        users = self.env["res.users"].sudo().search([
            ("active", "=", True),
            ("share", "=", False),
        ], order="name, id")

        reports = []
        for company in self._get_report_companies(config):
            # Most active time first (same time -> alphabetical); the email and
            # the PDF both use this list.
            company_rows = sorted(
                rows_by_company.get(company.id, []),
                key=lambda r: (-(r["active_seconds"] or 0), r["user"].lower()),
            )
            active_user_ids = {row["user_id"] for row in company_rows}
            total_active = sum(row["active_seconds"] or 0 for row in company_rows)
            inactive_users = [
                user.name or ""
                for user in users
                if company in user.company_ids and user.id not in active_user_ids
            ]
            reports.append({
                "company_id": company.id,
                "company": company.name or "",
                "title": "%s Report" % (company.name or ""),
                "rows": [{
                    "user": row["user"],
                    "active_time": self._format_duration(row["active_seconds"]),
                    "first_login": self._format_local_dt(row["first_login"], config.report_timezone),
                    "last_activity": self._format_local_dt(row["last_activity"], config.report_timezone),
                    "sessions": row["session_count"],
                } for row in company_rows],
                "inactive_users": inactive_users,
                "active_count": len(company_rows),
                "inactive_count": len(inactive_users),
                "total_active_label": self._format_duration(total_active),
            })
        return reports, range_label

    @api.model
    def generate_daily_summary(self, report_date=None, config=None):
        config = config or self.env["user.activity.config"].sudo().get_config()
        report_date = report_date or self._today_in_config_timezone(config)
        start_utc, end_utc = self._utc_bounds_for_date(report_date, config)

        sessions = self.env["user.activity.session"].sudo().search([
            ("login_at", ">=", start_utc),
            ("login_at", "<", end_utc),
        ], order="user_id, login_at")

        grouped = {}
        for session in sessions:
            key = (session.user_id.id, session.company_id.id)
            bucket = grouped.setdefault(key, {
                "user_id": session.user_id.id,
                "company_id": session.company_id.id,
                "first_login": session.login_at,
                "last_activity": session.last_activity_at,
                "active_seconds": 0,
                "session_count": 0,
            })
            bucket["first_login"] = min(bucket["first_login"], session.login_at)
            bucket["last_activity"] = max(bucket["last_activity"], session.last_activity_at)
            bucket["active_seconds"] += session.active_seconds or 0
            bucket["session_count"] += 1

        kept_ids = []
        for (user_id, company_id), vals in grouped.items():
            existing = self.sudo().search([
                ("date", "=", report_date),
                ("user_id", "=", user_id),
                ("company_id", "=", company_id),
            ], limit=1)
            write_vals = {
                "first_login": vals["first_login"],
                "last_activity": vals["last_activity"],
                "active_seconds": vals["active_seconds"],
                "session_count": vals["session_count"],
            }
            if existing:
                existing.write(write_vals)
                kept_ids.append(existing.id)
            else:
                write_vals.update({
                    "date": report_date,
                    "user_id": user_id,
                    "company_id": company_id,
                })
                kept_ids.append(self.sudo().create(write_vals).id)

        stale = self.sudo().search([("date", "=", report_date)])
        if kept_ids:
            stale = stale.filtered(lambda r: r.id not in kept_ids)
        if stale:
            stale.unlink()

        return self.sudo().browse(kept_ids)

    @api.model
    def _format_local_dt(self, dt_value, timezone_name):
        if not dt_value:
            return "-"
        tz = pytz.timezone(timezone_name or "UTC")
        if dt_value.tzinfo is None:
            dt_value = pytz.UTC.localize(dt_value)
        return dt_value.astimezone(tz).strftime("%I:%M %p")

    @api.model
    def _format_duration(self, seconds):
        seconds = int(seconds or 0)
        hours, remainder = divmod(seconds, 3600)
        minutes = remainder // 60
        return f"{hours:02d}h {minutes:02d}m"

    @api.model
    def _render_pdf_attachment(self, report_date, config):
        report_action = self.env.ref(
            "user_activity_tracker.action_report_user_activity"
        ).sudo()
        pdf_content, _report_type = self.env["ir.actions.report"].sudo()._render_qweb_pdf(
            report_action,
            res_ids=config.ids,
            data={
                "report_date": fields.Date.to_string(report_date),
                "report_time_from": config.report_time_from,
                "report_time_to": config.report_time_to,
            },
        )
        return pdf_content

    @api.model
    def _build_email_html(self, report_date, range_label, company_reports):
        th = "padding:6px;border:1px solid #ddd;text-align:left"
        td = "padding:6px;border:1px solid #ddd"
        date_label = escape(report_date.strftime("%d %b %Y"))
        range_html = (
            f"<p><strong>Report Time:</strong> {escape(range_label)}</p>" if range_label else ""
        )

        blocks = []
        last_index = len(company_reports) - 1
        for index, rep in enumerate(company_reports):
            if rep["rows"]:
                activity_rows = "".join(
                    "<tr>"
                    f"<td style='{td}'>{escape(r['user'])}</td>"
                    f"<td style='{td}'>{escape(r['active_time'])}</td>"
                    f"<td style='{td}'>{escape(r['first_login'])}</td>"
                    f"<td style='{td}'>{escape(r['last_activity'])}</td>"
                    f"<td style='{td};text-align:center'>{r['sessions']}</td>"
                    "</tr>"
                    for r in rep["rows"]
                )
            else:
                activity_rows = (
                    f"<tr><td colspan='5' style='{td}'>"
                    "No tracked user activity was recorded for the selected report period."
                    "</td></tr>"
                )

            if rep["inactive_users"]:
                inactive_rows = "".join(
                    f"<tr><td style='{td}'>{escape(name)}</td></tr>"
                    for name in rep["inactive_users"]
                )
            else:
                inactive_rows = (
                    f"<tr><td style='{td}'>"
                    "All enabled internal users have tracked activity in this report period."
                    "</td></tr>"
                )

            separator = (
                "margin-bottom:30px;padding-bottom:24px;border-bottom:2px solid #333"
                if index != last_index else ""
            )
            blocks.append(f"""
                <div style="{separator}">
                    <h2>{escape(rep['title'])}</h2>
                    <p><strong>Date:</strong> {date_label}</p>
                    {range_html}
                    <table style="border-collapse:collapse;width:100%">
                        <thead>
                            <tr style="background:#f2f2f2">
                                <th style="{th}">User</th>
                                <th style="{th}">Active Time</th>
                                <th style="{th}">First Login</th>
                                <th style="{th}">Last Activity</th>
                                <th style="{th};text-align:center">Sessions</th>
                            </tr>
                        </thead>
                        <tbody>{activity_rows}</tbody>
                    </table>
                    <p style="margin-top:14px">
                        <strong>Total tracked active time:</strong> {escape(rep['total_active_label'])}
                    </p>
                    <h3 style="margin-top:20px">Inactive Users (No Tracked Activity)</h3>
                    <table style="border-collapse:collapse;width:100%">
                        <thead>
                            <tr style="background:#f2f2f2"><th style="{th}">User</th></tr>
                        </thead>
                        <tbody>{inactive_rows}</tbody>
                    </table>
                </div>
            """)

        return f"""
            <div style="font-family:Arial,sans-serif">
                {''.join(blocks)}
                <p style="font-size:12px;color:#666">
                    Active time is estimated from browser activity heartbeats; long idle gaps are not counted.
                </p>
                <p style="font-size:12px;color:#666">
                    A PDF copy is attached for easy sharing/forwarding.
                </p>
            </div>
        """

    @api.model
    def send_daily_email(self, report_date=None, config=None):
        config = config or self.env["user.activity.config"].sudo().get_config()
        report_date = report_date or config._get_target_report_date()

        recipients = (config.recipient_emails or "").replace(";", ",").strip(" ,")
        if not recipients:
            raise UserError(_("No user activity report recipients are configured."))

        company_reports, range_label = self._build_company_reports(report_date, config)
        body_html = self._build_email_html(report_date, range_label, company_reports)

        if len(company_reports) == 1:
            subject = f"{company_reports[0]['title']} - {report_date.strftime('%d %b %Y')}"
        else:
            subject = f"User Activity Report - {report_date.strftime('%d %b %Y')}"

        company = self.env.company
        email_from = (
            config.sender_email
            or self.env.user.email_formatted
            or company.email
            or "noreply@localhost"
        )

        # Generate the native Odoo QWeb PDF before creating the mail.
        pdf_content = self._render_pdf_attachment(report_date, config)
        pdf_name = f"User_Activity_Report_{report_date.strftime('%Y-%m-%d')}.pdf"

        mail = self.env["mail.mail"].sudo().create({
            "subject": subject,
            "body_html": body_html,
            "email_to": recipients,
            "email_from": email_from,
            "auto_delete": False,
        })

        attachment = self.env["ir.attachment"].sudo().create({
            "name": pdf_name,
            "type": "binary",
            "raw": pdf_content,
            "mimetype": "application/pdf",
            "res_model": "mail.mail",
            "res_id": mail.id,
        })
        mail.write({"attachment_ids": [(4, attachment.id)]})

        # Keep the mail record and report a real success/failure to the caller.
        mail.send()
        if mail.state != "sent":
            reason = mail.failure_reason or _("Odoo marked the email as Delivery Failed.")
            _logger.error("User Activity Tracker: report email failed: %s", reason)
            return {
                "success": False,
                "mail_id": mail.id,
                "reason": reason,
            }

        return {
            "success": True,
            "mail_id": mail.id,
            "attachment_id": attachment.id,
        }

    @api.model
    def cron_check_daily_report(self):
        """Runs every 5 minutes; each active configuration follows its own schedule."""
        self.env["user.activity.session"].sudo().close_stale_sessions()

        config_model = self.env["user.activity.config"].sudo()
        configs = config_model.search([("active", "=", True)], order="id") or config_model.get_config()
        for config in configs:
            try:
                self._run_config_schedule(config)
            except Exception:
                # One broken configuration must not stop the others.
                self.env.cr.rollback()
                _logger.exception(
                    "User Activity Tracker: scheduled report failed for configuration '%s'",
                    config.display_name,
                )
        return True

    @api.model
    def _run_config_schedule(self, config):
        tz = pytz.timezone(config.report_timezone or "UTC")
        local_now = datetime.now(pytz.UTC).astimezone(tz)
        today = local_now.date()

        current_minutes = (local_now.hour * 60) + local_now.minute
        report_minutes = (config.report_hour * 60) + config.report_minute

        if current_minutes < report_minutes:
            return

        try:
            target_date = config._get_target_report_date()
        except UserError as exc:
            _logger.warning(
                "User Activity Tracker: automatic report '%s' skipped: %s", config.display_name, exc
            )
            return

        # Today/Yesterday modes send once per scheduler day. Custom mode sends
        # the chosen data date only once until the configured Report Date changes.
        if config.report_mode != "custom":
            if config.last_report_date == today and config.last_sent_data_date == target_date:
                return
        else:
            if config.last_sent_data_date == target_date:
                return

        if not (config.recipient_emails or "").strip():
            _logger.debug(
                "User Activity Tracker: configuration '%s' has no recipient; nothing sent.",
                config.display_name,
            )
            return

        # ---- Flood protection -------------------------------------------------
        # Failed sends are retried at most MAX_SEND_ATTEMPTS times per report
        # date, and never closer together than SEND_RETRY_GAP.
        now = fields.Datetime.now()
        same_target = config.last_attempt_data_date == target_date
        failed_so_far = config.failed_attempts if same_target else 0
        if failed_so_far >= self.MAX_SEND_ATTEMPTS:
            return
        if config.last_attempt_at and now - config.last_attempt_at < self.SEND_RETRY_GAP:
            return

        # Mark as sent and COMMIT *before* sending. Whatever happens after the
        # SMTP call (error, rollback, crash), this report can never go out twice.
        previous = {
            "last_report_date": config.last_report_date,
            "last_sent_data_date": config.last_sent_data_date,
        }
        config.sudo().write({
            "last_report_date": today,
            "last_sent_data_date": target_date,
            "last_attempt_at": now,
            "last_attempt_data_date": target_date,
            "failed_attempts": failed_so_far,
        })
        self.env.cr.commit()

        try:
            self.generate_daily_summary(report_date=target_date, config=config)
            result = self.send_daily_email(report_date=target_date, config=config)
        except Exception as exc:
            _logger.exception(
                "User Activity Tracker: automatic report '%s' raised an error", config.display_name
            )
            self.env.cr.rollback()
            result = {"success": False, "reason": str(exc)}

        if result.get("success"):
            config.sudo().write({"failed_attempts": 0})
            return

        # Real failure: undo the "sent" mark so it can be retried (limited).
        config.sudo().write(dict(previous, failed_attempts=failed_so_far + 1))
        _logger.error(
            "User Activity Tracker: automatic report '%s' failed for %s (attempt %s of %s): %s",
            config.display_name, target_date, failed_so_far + 1,
            self.MAX_SEND_ATTEMPTS, result.get("reason"),
        )
