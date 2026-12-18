import hashlib
import json
import logging

from odoo import SUPERUSER_ID, api, http
from odoo.http import request
from odoo.modules.registry import Registry
from odoo.addons.web.controllers.session import Session as WebSessionController

_logger = logging.getLogger(__name__)


def _session_hash():
    """Return a one-way fingerprint of the current Odoo session id."""
    sid = getattr(request.session, "sid", None)
    if not sid:
        return False
    return hashlib.sha256(str(sid).encode("utf-8")).hexdigest()


def _client_info():
    http_request = request.httprequest
    forwarded_for = http_request.headers.get("X-Forwarded-For", "")
    ip_address = (
        forwarded_for.split(",")[0].strip()
        if forwarded_for
        else http_request.remote_addr
    )
    user_agent = http_request.headers.get("User-Agent", "")
    return ip_address, user_agent


def _close_from_session_storage(reason, browser_key=None):
    """
    Close the tracked row BEFORE Odoo destroys its own session.

    /web/session/logout has auth='none', therefore this helper deliberately uses
    the database name + session uid and opens its own short superuser cursor.
    """
    uid = getattr(request.session, "uid", None)
    db = getattr(request.session, "db", None) or request.db

    if not uid or not db:
        return False

    try:
        registry = Registry(db)
        with registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            result = env["user.activity.session"].close_current_session(
                user_id=uid,
                session_hash=_session_hash(),
                browser_key=browser_key,
                reason=reason,
            )
            cr.commit()
            return result
    except Exception:
        # Logout must NEVER be blocked just because tracking could not be saved.
        _logger.exception("User Activity Tracker: could not record session end")
        return False


class UserActivityController(http.Controller):

    @http.route(
        "/user_activity/heartbeat",
        type="jsonrpc",
        auth="user",
        methods=["POST"],
        csrf=False,
        readonly=False,
    )
    def heartbeat(self, browser_key=None, **kwargs):
        ip_address, user_agent = _client_info()

        session_id = request.env["user.activity.session"].sudo().register_heartbeat(
            request.env.user,
            browser_key=browser_key,
            session_hash=_session_hash(),
            ip_address=ip_address,
            user_agent=user_agent,
            company=request.env.company,
        )
        return {"ok": True, "session_id": session_id}

    @http.route(
        "/user_activity/end_session",
        type="http",
        auth="user",
        methods=["POST"],
        csrf=False,
        readonly=False,
    )
    def end_session(self, **kwargs):
        """
        Endpoint used by navigator.sendBeacon() during pagehide.

        pagehide also occurs on reload/navigation, so the reason is deliberately
        named page_unload instead of claiming every event is a formal logout.
        """
        browser_key = None
        requested_reason = "page_unload"

        try:
            payload = request.httprequest.get_json(silent=True) or {}
            browser_key = payload.get("browser_key")
            if payload.get("reason") == "logout":
                requested_reason = "logout"
        except Exception:
            _logger.debug("User Activity Tracker: invalid end-session beacon body")

        request.env["user.activity.session"].sudo().close_current_session(
            user_id=request.env.uid,
            session_hash=_session_hash(),
            browser_key=browser_key,
            reason=requested_reason,
        )

        return request.make_response("ok", headers=[("Content-Type", "text/plain")])


class TrackedWebSession(WebSessionController):
    """
    Extend Odoo 19's own session controller.

    This captures a real Odoo logout even if JavaScript page-unload delivery
    is skipped by the browser.
    """

    @http.route(
        "/web/session/logout",
        type="http",
        auth="none",
        readonly=False,
    )
    def logout(self, redirect="/odoo"):
        _close_from_session_storage(reason="logout")
        return super().logout(redirect=redirect)

    @http.route(
        "/web/session/destroy",
        type="jsonrpc",
        auth="user",
        readonly=False,
    )
    def destroy(self):
        _close_from_session_storage(reason="session_destroyed")
        return super().destroy()
