import { useEffect } from '@odoo/owl';

import { browser } from '@web/core/browser/browser';
import { patch } from '@web/core/utils/patch';

import { StatusBarField } from '@web/views/fields/statusbar/statusbar_field';

/**
 * Re-fit the statusbar whenever the room it has changes, not only when the
 * window does.
 *
 * Odoo decides how many steps fit once per render and again on a window
 * `resize`. The theme changes the room a form has without either: expanding
 * the form, dragging the chatter's width, the side rail collapsing. A
 * statusbar measured while the sheet was narrow then stays folded into a
 * single "current step" button after the sheet has grown wide enough for
 * every step, until someone happens to resize the window.
 *
 * A render is all it takes - Odoo re-measures on every render - so this only
 * watches the bar the field sits in and asks for one when its width changes.
 */
patch(StatusBarField.prototype, {
    setup() {
        super.setup();
        useEffect(
            (root) => {
                const bar = root?.closest('.o_form_statusbar');
                if (!bar) {
                    return;
                }
                // Unset, so the observer's first report - which it always
                // sends once it starts watching - re-fits too. Switching the
                // form between its two layouts mounts it afresh, and Odoo's
                // own first measurement can land before the new layout has
                // settled; by the time the bar is watched it may already be at
                // its final width, so waiting for a *change* would never come.
                let width = null;
                // On the next frame, never synchronously. Odoo marks itself as
                // mid-fit until the frame after it measures, and a render asked
                // for inside that window is skipped rather than queued - which
                // is exactly when the first report arrives.
                let frame = null;
                const refit = () => {
                    browser.cancelAnimationFrame(frame);
                    frame = browser.requestAnimationFrame(() => {
                        frame = null;
                        this.render();
                    });
                };
                const observer = new ResizeObserver(() => {
                    // Height changes come from the fit itself folding or
                    // unfolding steps; only a change of width is new room.
                    if (bar.clientWidth !== width) {
                        width = bar.clientWidth;
                        refit();
                    }
                });
                observer.observe(bar);
                return () => {
                    observer.disconnect();
                    browser.cancelAnimationFrame(frame);
                };
            },
            () => [this.rootRef.el]
        );
    },
});
