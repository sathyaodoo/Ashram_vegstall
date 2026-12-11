import { onWillUnmount, reactive, useEffect, useState } from '@odoo/owl';

import { _t } from '@web/core/l10n/translation';
import { browser } from '@web/core/browser/browser';
import { patch } from '@web/core/utils/patch';

import { SIZES } from '@web/core/ui/ui_service';
import { FormController } from '@web/views/form/form_controller';
import { FormRenderer } from '@web/views/form/form_renderer';

/**
 * Focus mode: one control in the form's control panel that switches the whole
 * form between two layouts.
 *
 *   minimised   the record beside its chatter - 70% form, 30% chatter
 *   expanded    the record across the full width, chatter underneath it
 *
 * The chatter is never hidden. Both states show all of it; what changes is
 * where it sits, so nothing a user was reading disappears when they change the
 * shape of the page.
 *
 * The state is shared through a module-level `reactive` rather than a service
 * because two different components need it: the controller renders the button,
 * and the renderer decides the layout. Reading it with `useState` in each means
 * one click re-renders both, with no event plumbing between them.
 */

const FOCUS_KEY = 'iza_web_theme.form_focus';
const FOCUS_CLASS = 'iza_form_focus';

/**
 * Storage can throw outright in a private window or with site data blocked, so
 * every access is guarded and the theme falls back to "off" rather than
 * breaking the form it is decorating.
 */
function readFocus() {
    try {
        return browser.localStorage.getItem(FOCUS_KEY) === 'true';
    } catch {
        return false;
    }
}

export const formFocusState = reactive({ focus: readFocus() });

function setFocus(value) {
    formFocusState.focus = value;
    try {
        browser.localStorage.setItem(FOCUS_KEY, value ? 'true' : 'false');
    } catch {
        // A preference that cannot be remembered still works for this session.
    }
}

// -- The control -------------------------------------------------------------

patch(FormController.prototype, {
    setup() {
        super.setup();
        this.izaFormTools = useState(formFocusState);

        // The body class exists only while a form is on screen, and never comes
        // from a dialog - a dialog form shares the body with the form behind it,
        // and rearranging a view the user cannot see would be the wrong thing
        // to do.
        if (this.env.inDialog) {
            return;
        }
        useEffect(
            (focus) => {
                document.body.classList.toggle(FOCUS_CLASS, focus);
                return () => document.body.classList.remove(FOCUS_CLASS);
            },
            () => [this.izaFormTools.focus]
        );
        onWillUnmount(() => document.body.classList.remove(FOCUS_CLASS));
    },

    get izaFocusModeLabel() {
        return this.izaFormTools.focus
            ? _t('Show the chatter beside the record')
            : _t('Expand: use the full width, chatter below');
    },

    izaToggleFocusMode() {
        setFocus(!this.izaFormTools.focus);
    },
});

// -- The layout --------------------------------------------------------------

patch(FormRenderer.prototype, {
    setup() {
        super.setup();
        this.izaFormFocus = useState(formFocusState);
    },

    /**
     * `mailLayout` is Odoo's own decision about where the chatter goes, and the
     * form compiler builds the whole arrangement from its answer. Overriding it
     * is what makes expanding a one-word change rather than a rearrangement of
     * the DOM: the chatter keeps its single instance, its messages and its
     * draft, and Odoo moves it.
     *
     * Only the two plain chatter layouts are touched. `COMBO`, the external
     * window variants and `NONE` are left exactly as Odoo decided - those
     * involve the attachment viewer or a popped-out window, where a second
     * opinion about the layout would do harm.
     *
     * Odoo only offers the side layout above `XXL` (1534px), which leaves every
     * 1366 and 1440 laptop with the chatter underneath the record even when
     * minimised. `XL` (1200px) is the width at which 70/30 still gives the
     * chatter a usable column, so that is the line used here. Below it the
     * chatter goes under the record whichever state the control is in - there
     * is no room for two columns, and Odoo's stacked layout is correct.
     */
    mailLayout(hasAttachmentContainer) {
        const layout = super.mailLayout(hasAttachmentContainer);
        if (layout !== 'SIDE_CHATTER' && layout !== 'BOTTOM_CHATTER') {
            return layout;
        }
        if (this.izaFormFocus.focus) {
            return 'BOTTOM_CHATTER';
        }
        return this.uiService.size >= SIZES.XL ? 'SIDE_CHATTER' : 'BOTTOM_CHATTER';
    },
});
