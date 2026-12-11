/** @odoo-module **/

/**
 * The toast service: owns the live notes, their countdowns, and the
 * configuration that came down with the session.
 *
 * Deliberately separate from Odoo's own notification service. That one exists
 * for messages the user must not miss, and it pops and vanishes. These are
 * ambient confirmations of what just happened, and they glide.
 */

import { registry } from "@web/core/registry";
import { browser } from "@web/core/browser/browser";
import { session } from "@web/session";
import { _t } from "@web/core/l10n/translation";
import { reactive } from "@odoo/owl";

import { ActionToastContainer } from "./action_toast_container";

// Mirrors DEFAULT_CONFIG in models/ir_http.py. Kept here as well so the client
// still behaves if the session says nothing (an old session, a login page, a
// test harness).
const DEFAULT_CONFIG = {
    enabled: true,
    position: "top-right",
    duration: 3000,
    status_duration: 6000,
    on_create: true,
    on_save: true,
    on_status: true,
    excluded_models: ["res.config.settings"],
};

// More than this on screen at once stops being feedback and starts being a
// wall; the oldest make room for the newest.
const MAX_VISIBLE = 4;

const ICONS = {
    success: "fa-check-circle",
    info: "fa-info-circle",
    warning: "fa-exclamation-triangle",
    danger: "fa-times-circle",
};

export const actionToastService = {
    dependencies: [],

    start() {
        const config = Object.assign(
            {},
            DEFAULT_CONFIG,
            session.iza_action_toasts || {}
        );
        const excluded = new Set(config.excluded_models || []);

        const toasts = reactive({});
        // Timers live outside the reactive object on purpose: ticking them
        // there would re-render the whole stack on every countdown update.
        const timers = new Map();
        let nextId = 0;

        function remove(id) {
            const timer = timers.get(id);
            if (timer && timer.handle) {
                browser.clearTimeout(timer.handle);
            }
            timers.delete(id);
            delete toasts[id];
        }

        /** Start the slide-out; `remove` follows once the animation ends. */
        function close(id) {
            const toast = toasts[id];
            if (!toast || !toast.visible) {
                return;
            }
            toast.visible = false;
            const timer = timers.get(id);
            if (timer && timer.handle) {
                browser.clearTimeout(timer.handle);
                timer.handle = null;
            }
        }

        function schedule(id, delay) {
            const timer = timers.get(id);
            if (!timer || delay <= 0) {
                return;
            }
            timer.startedAt = Date.now();
            timer.remaining = delay;
            timer.handle = browser.setTimeout(() => close(id), delay);
        }

        /** Hovering holds the note - and its progress bar - exactly where it is. */
        function pause(id) {
            const timer = timers.get(id);
            const toast = toasts[id];
            if (!timer || !toast || !timer.handle) {
                return;
            }
            browser.clearTimeout(timer.handle);
            timer.handle = null;
            timer.remaining = Math.max(0, timer.remaining - (Date.now() - timer.startedAt));
            toast.paused = true;
        }

        function resume(id) {
            const timer = timers.get(id);
            const toast = toasts[id];
            if (!timer || !toast || timer.handle || !toast.visible) {
                return;
            }
            toast.paused = false;
            schedule(id, timer.remaining || config.duration);
        }

        function trimOverflow() {
            const live = Object.values(toasts).filter((toast) => toast.visible);
            if (live.length <= MAX_VISIBLE) {
                return;
            }
            live
                .sort((a, b) => a.id - b.id)
                .slice(0, live.length - MAX_VISIBLE)
                .forEach((toast) => close(toast.id));
        }

        /**
         * @param {string} message
         * @param {Object} [options]
         * @param {string} [options.title] bold first line, usually the record
         * @param {"success"|"info"|"warning"|"danger"} [options.type]
         * @param {number} [options.duration] ms, 0 for a note that waits
         * @returns {Function} closes this note
         */
        function add(message, options = {}) {
            const id = ++nextId;
            const duration = options.duration ?? config.duration;
            toasts[id] = {
                id,
                message,
                title: options.title || "",
                type: options.type || "success",
                icon: options.icon || ICONS[options.type || "success"],
                duration,
                paused: false,
                visible: true,
            };
            timers.set(id, { handle: null, remaining: duration, startedAt: Date.now() });
            if (duration > 0) {
                schedule(id, duration);
            }
            trimOverflow();
            return () => close(id);
        }

        /** True when this model should speak up at all. */
        function isEnabled(resModel) {
            return !!(config.enabled && resModel && !excluded.has(resModel));
        }

        function notifySave(name, isNew) {
            if (isNew ? !config.on_create : !config.on_save) {
                return;
            }
            add(isNew ? _t("Created") : _t("Saved"), {
                title: name,
                type: "success",
                duration: config.duration,
            });
        }

        function notifyStatus(name, label) {
            if (!config.on_status || !label) {
                return;
            }
            add(_t("Status changed to %s", label), {
                title: name,
                type: "info",
                icon: "fa-exchange",
                duration: config.status_duration,
            });
        }

        registry.category("main_components").add(
            "IzaActionToastContainer",
            {
                Component: ActionToastContainer,
                props: { toasts, config, remove, pause, resume, close },
            },
            { sequence: 95 }
        );

        const api = { add, close, isEnabled, notifySave, notifyStatus, config };
        // A support handle. `odoo.izaActionToast.add("test")` in the console
        // answers "is this module actually live in this page?" in one line,
        // which is otherwise guesswork against a cached bundle.
        odoo.izaActionToast = api;
        return api;
    },
};

registry.category("services").add("iza_action_toast", actionToastService);
