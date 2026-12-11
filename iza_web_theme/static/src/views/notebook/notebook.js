import { useEffect } from '@odoo/owl';

import { patch } from '@web/core/utils/patch';

import { Notebook } from '@web/core/notebook/notebook';

const ENTER_CLASS = 'iza_pane_enter';

/**
 * Give notebook tabs the same entrance the rest of the shell has.
 *
 * Two things make this awkward. The pane element is reused across pages, and
 * Odoo drops the Bootstrap `show` class in `activatePage` then restores it in an
 * effect - both inside one frame, so the transparent state is never painted and
 * a CSS transition on that class can never run.
 *
 * Restarting a keyframe animation works, but it has to happen *after* the
 * re-render: OWL rebuilds the pane's class attribute from the template, so a
 * class added during `activatePage` is wiped before it ever takes effect. Hence
 * the effect keyed on the current page, which is the same hook Odoo uses to put
 * `show` back.
 */
patch(Notebook.prototype, {
    setup() {
        super.setup();
        useEffect(
            () => {
                const pane = this.activePane?.el;
                if (!pane) {
                    return;
                }
                pane.classList.remove(ENTER_CLASS);
                // Reading a layout property flushes the removal, which is what
                // makes the animation start over instead of being ignored.
                void pane.offsetWidth;
                pane.classList.add(ENTER_CLASS);
            },
            () => [this.state.currentPage]
        );
    },
});
