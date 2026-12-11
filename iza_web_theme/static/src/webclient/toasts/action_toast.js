/** @odoo-module **/

/**
 * One note.
 *
 * The bar along the bottom is a pure CSS animation whose duration is the
 * note's lifetime, so what the user watches drain really is the time left.
 * Hovering adds a class that pauses the animation, and the service pauses its
 * timer on the same event, so the two never drift apart.
 */

import { Component } from "@odoo/owl";

export class ActionToast extends Component {
    static template = "iza_web_theme.ActionToast";
    static props = {
        toast: Object,
        className: { type: String, optional: true },
        onClose: Function,
        onPause: Function,
        onResume: Function,
    };

    get progressStyle() {
        return `animation-duration: ${this.props.toast.duration}ms;`;
    }

    get hasProgress() {
        return this.props.toast.duration > 0;
    }
}
