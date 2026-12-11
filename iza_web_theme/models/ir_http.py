import logging

from odoo import api, models
from odoo.http import request

from .action_toasts import ALWAYS_EXCLUDED, DEFAULT_CONFIG

_logger = logging.getLogger(__name__)


class IrHttp(models.AbstractModel):

    _inherit = "ir.http"

    #----------------------------------------------------------
    # Helper
    #----------------------------------------------------------

    @api.model
    def _iza_use_dark_color_scheme(self):
        """Whether the dark asset bundle should be served for this request.

        Odoo Community always serves the light bundle (only Enterprise reads
        the `color_scheme` cookie). Reading the stored preference first serves
        Light and Dark correctly on the very first request; "System" falls back
        to the cookie, because the operating system setting is only visible to
        the browser.
        """
        if not request:
            return False
        user = self.env.user
        appearance = user._is_internal() and user.theme_appearance or 'system'
        if appearance == 'dark':
            return True
        if appearance == 'light':
            return False
        return request.httprequest.cookies.get('color_scheme') == 'dark'

    #----------------------------------------------------------
    # Functions
    #----------------------------------------------------------

    def color_scheme(self):
        # Odoo 19 picks the backend stylesheet bundle from this value (passed
        # to `web.webclient_bootstrap` through `webclient_rendering_context`).
        # Community always answers "light", so the stored preference - and the
        # cookie for "System" - is honoured here instead of in the template.
        return 'dark' if self._iza_use_dark_color_scheme() else 'light'

    def session_info(self):
        result = super(IrHttp, self).session_info()

        # Shipped with the session so the web client has it before the first
        # record is ever saved - no round trip, and no chance of a toast firing
        # with the wrong duration on the first save of the session.
        try:
            result['iza_action_toasts'] = self.env[
                'res.config.settings']._get_action_toast_config()
        except Exception:  # pragma: no cover - never break the web client
            _logger.exception('Could not read the action toast configuration')
            result['iza_action_toasts'] = dict(
                DEFAULT_CONFIG, excluded_models=list(ALWAYS_EXCLUDED))

        if self.env.user._is_internal():
            result.update({
                'theme_appearance': self.env.user.theme_appearance,
                'theme_density': self.env.user.theme_density,
                # Which bundle this page was actually served with, so the
                # client only reloads when it needs a different one.
                'theme_color_scheme': (
                    'dark' if self._iza_use_dark_color_scheme() else 'light'
                ),
            })
            for company in self.env.user.company_ids.with_context(bin_size=True):
                result['user_companies']['allowed_companies'][company.id].update({
                    'has_background_image': bool(company.background_image),
                })
        return result
