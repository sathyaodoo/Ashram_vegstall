import { patch } from '@web/core/utils/patch';

import { FormStatusIndicator } from '@web/views/form/form_status_indicator/form_status_indicator';

/**
 * Adds a Back action beside the form's Save and Discard buttons.
 *
 * `env.config.historyBack()` is the action service's own way back - the same
 * path a breadcrumb click takes, so it goes through the unsaved-changes guard
 * and falls back to the default app when there is no previous view. The browser
 * history is only a fallback for the rare case where a form is rendered outside
 * an action (a dialog, an embedded view) and has no config to ask.
 */
patch(FormStatusIndicator.prototype, {
    back() {
        if (this.env.config?.historyBack) {
            this.env.config.historyBack();
        } else {
            window.history.back();
        }
    },
});
