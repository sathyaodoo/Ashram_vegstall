/** @odoo-module **/

/**
 * The stack of notes, mounted once for the whole web client.
 *
 * Each note is wrapped in the framework's Transition so it enters and leaves
 * through CSS classes rather than appearing and disappearing. `onLeave` is
 * what finally drops it from the store, which is why the leave duration here
 * and the transition duration in the CSS have to agree.
 */

import { Component, useState } from "@odoo/owl";
import { Transition } from "@web/core/transition";

import { ActionToast } from "./action_toast";

// How long the leave animation runs. Must match the transition duration in
// action_toast.css, or a note is dropped mid-slide.
//
// Defined here rather than imported from the service on purpose: the
// service imports this container in order to register it, so importing
// anything back from the service forms a cycle - and Odoo's module loader
// refuses to load *both* modules in a cycle, which silently takes the whole
// service down.
export const LEAVE_DURATION = 320;

export class ActionToastContainer extends Component {
    static template = "iza_web_theme.ActionToastContainer";
    static components = { ActionToast, Transition };
    static props = {
        toasts: Object,
        config: Object,
        remove: Function,
        pause: Function,
        resume: Function,
        close: Function,
    };

    setup() {
        this.toasts = useState(this.props.toasts);
        this.leaveDuration = LEAVE_DURATION;
    }

    /** Oldest first, so a new note joins the end of the queue. */
    get orderedToasts() {
        return Object.values(this.toasts).sort((a, b) => a.id - b.id);
    }

    get positionClass() {
        const position = (this.props.config && this.props.config.position) || "top-right";
        return `iza_toasts_${position}`;
    }
}
