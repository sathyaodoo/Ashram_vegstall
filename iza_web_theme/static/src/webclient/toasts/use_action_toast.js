/** @odoo-module **/

/**
 * Get the toast service without ever being able to break the view that asked
 * for it.
 *
 * These notes are decoration. If the service failed to start for any reason,
 * a form view must still open, so the fallback is a silent stand-in with the
 * same shape rather than the exception `useService` would otherwise throw.
 */

import { useService } from "@web/core/utils/hooks";

const SILENT = {
    isEnabled: () => false,
    notifySave: () => {},
    notifyStatus: () => {},
    add: () => () => {},
    close: () => {},
};

export function useActionToast() {
    try {
        return useService("iza_action_toast");
    } catch (error) {
        console.warn("Action toasts unavailable:", error);
        return SILENT;
    }
}
