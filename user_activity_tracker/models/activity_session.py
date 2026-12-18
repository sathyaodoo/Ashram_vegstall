import logging
from datetime import timedelta

import pytz

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class UserActivitySession(models.Model):
    _name = "user.activity.session"
    _description = "User Activity Session"
    _order = "login_at desc"
    _rec_name = "user_id"

    user_id = fields.Many2one("res.users", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", required=True, index=True, ondelete="cascade")

    # Browser key is generated in localStorage. It lets us distinguish browsers.
    browser_key = fields.Char(required=True, index=True)

    # We NEVER store the raw Odoo session id. The controller passes only a SHA-256
    # fingerprint so an activity row cannot be used to hijack an Odoo login.
    session_hash = fields.Char(string="Odoo Session Fingerprint", index=True)

    login_at = fields.Datetime(required=True, default=fields.Datetime.now, index=True)
    last_activity_at = fields.Datetime(required=True, default=fields.Datetime.now, index=True)

    # Kept as logout_at internally for backwards compatibility with v1-v3 data,
    # but displayed as "Session End" because not every end is a formal logout.
    # logout_at = fields.Datetime(string="Session End", index=True)

    active_seconds = fields.Integer(default=0, readonly=True)
    active_hours = fields.Float(compute="_compute_active_hours", string="Active Hours")

    ip_address = fields.Char()
    user_agent = fields.Char()

    state = fields.Selection(
        [("open", "Open"), ("closed", "Closed")],
        required=True,
        default="open",
        index=True,
    )

    end_reason = fields.Selection(
        [
            ("logout", "Logged Out"),
            ("session_destroyed", "Odoo Session Destroyed"),
            ("page_unload", "Page Closed / Reloaded"),
            ("idle_timeout", "Idle Timeout"),
            ("day_boundary", "Day Boundary"),
        ],
        string="End Reason",
        index=True,
    )

    @api.depends("active_seconds")
    def _compute_active_hours(self):
        for rec in self:
            rec.active_hours = (rec.active_seconds or 0) / 3600.0

    @api.model
    def _local_date(self, dt_value, timezone_name):
        if not dt_value:
            return False
        tz = pytz.timezone(timezone_name or "UTC")
        if dt_value.tzinfo is None:
            dt_value = pytz.UTC.localize(dt_value)
        return dt_value.astimezone(tz).date()

    def _close(self, reason, end_at=None):
        """Close tracked sessions without counting a long idle gap as work."""
        end_at = end_at or fields.Datetime.now()

        for session in self.sudo():
            if session.state != "open":
                continue

            active_seconds = session.active_seconds or 0
            if session.last_activity_at:
                gap = max(0, int((end_at - session.last_activity_at).total_seconds()))

                # Heartbeat is normally every 60 seconds. If logout/page unload
                # arrives soon after the last heartbeat, count that small tail.
                # Never count a long gap as activity.
                if gap <= 90:
                    active_seconds += gap

            session.write({
                "state": "closed",
              #  "logout_at": end_at,
                "last_activity_at": max(session.last_activity_at or end_at, end_at),
                "active_seconds": active_seconds,
                "end_reason": reason,
            })
        return True

    @api.model
    def close_current_session(
        self,
        user_id,
        session_hash=None,
        browser_key=None,
        reason="logout",
        end_at=None,
    ):
        """
        Close only the session belonging to this Odoo login/browser where possible.

        Matching priority:
          1. user + Odoo session fingerprint
          2. user + browser key
          3. most recent open session for the user
        """
        if not user_id:
            return False

        base_domain = [
            ("user_id", "=", int(user_id)),
            ("state", "=", "open"),
        ]

        session = self.browse()

        if session_hash:
            session = self.sudo().search(
                base_domain + [("session_hash", "=", session_hash)],
                order="id desc",
                limit=1,
            )

        if not session and browser_key:
            session = self.sudo().search(
                base_domain + [("browser_key", "=", browser_key[:128])],
                order="id desc",
                limit=1,
            )

        if not session:
            session = self.sudo().search(base_domain, order="id desc", limit=1)

        if session:
            session._close(reason=reason, end_at=end_at)
            return session.id

        return False

    @api.model
    def register_heartbeat(
        self,
        user,
        browser_key,
        session_hash=None,
        ip_address=None,
        user_agent=None,
        company=None,
    ):
        if not user or not user.id or user._is_public():
            return False

        # Attribute activity to the company the user is currently working in
        # (company switcher), not just their default company.
        company = company or user.company_id

        now = fields.Datetime.now()
        config = self.env["user.activity.config"].sudo().get_config()
        timeout_seconds = max(config.idle_timeout_minutes, 1) * 60

        browser_key = (browser_key or "").strip()[:128] or "unknown"
        session_hash = (session_hash or "").strip()[:128] or False

        # Prefer the Odoo session fingerprint, because the same browser may have
        # multiple Odoo sessions over time.
        domain = [
            ("user_id", "=", user.id),
            ("company_id", "=", company.id),
            ("state", "=", "open"),
        ]
        if session_hash:
            domain.append(("session_hash", "=", session_hash))
        else:
            domain.append(("browser_key", "=", browser_key))

        session = self.sudo().search(domain, order="id desc", limit=1)

        if session:
            gap = max(0, int((now - session.last_activity_at).total_seconds()))
            crossed_day = (
                self._local_date(session.last_activity_at, config.report_timezone)
                != self._local_date(now, config.report_timezone)
            )

            if crossed_day:
                session._close(reason="day_boundary", end_at=session.last_activity_at)
                session = False
            elif gap > timeout_seconds:
                # Do not pretend the user worked until "now"; close at the last
                # confirmed heartbeat.
                session._close(reason="idle_timeout", end_at=session.last_activity_at)
                session = False
            else:
                increment = min(gap, 90)
                session.write({
                    "last_activity_at": now,
                    "active_seconds": (session.active_seconds or 0) + increment,
                    "ip_address": ip_address or session.ip_address,
                    "user_agent": (user_agent or session.user_agent or "")[:512],
                    "session_hash": session_hash or session.session_hash,
                    "browser_key": browser_key,
                })

        if not session:
            session = self.sudo().create({
                "user_id": user.id,
                "company_id": company.id,
                "browser_key": browser_key,
                "session_hash": session_hash,
                "login_at": now,
                "last_activity_at": now,
                "ip_address": ip_address,
                "user_agent": (user_agent or "")[:512],
                "state": "open",
            })

        return session.id

    @api.model
    def close_stale_sessions(self):
        config = self.env["user.activity.config"].sudo().get_config()
        timeout_seconds = max(config.idle_timeout_minutes, 1) * 60
        now = fields.Datetime.now()
        cutoff = now - timedelta(seconds=timeout_seconds)

        sessions = self.sudo().search([
            ("state", "=", "open"),
            ("last_activity_at", "<", cutoff),
        ])

        for session in sessions:
            # Session End = last confirmed activity, not the later cron run time.
            session._close(reason="idle_timeout", end_at=session.last_activity_at)

        return len(sessions)
