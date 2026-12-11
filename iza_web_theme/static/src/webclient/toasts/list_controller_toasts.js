/** @odoo-module **/

/**
 * List views: the same feedback for rows edited in place, including multi-edit
 * (which saves each affected record, so each gets its own note).
 *
 * A list has no statusbar to learn from, so the status field is found by name
 * and the comparison is made against a snapshot taken at render time. The
 * snapshot deliberately ignores rows that are being edited — see StatusTracker.
 */

import { patch } from "@web/core/utils/patch";
import { ListController } from "@web/views/list/list_controller";
import { onRendered } from "@odoo/owl";

import { StatusTracker, loadedRecords, recordName } from "./record_status";
import { useActionToast } from "./use_action_toast";

patch(ListController.prototype, {
    setup() {
        super.setup();
        this.izaToast = useActionToast();
        this.izaToastTracker = new StatusTracker();
        this.izaToastWasNew = false;
        onRendered(() => {
            if (this.izaToastActive()) {
                this.izaToastTracker.snapshot(loadedRecords(this.model.root));
            }
        });
    },

    izaToastActive() {
        const root = this.model && this.model.root;
        if (!root || this.env.inDialog) {
            return false;
        }
        return this.izaToast.isEnabled(root.resModel);
    },

    async onWillSaveRecord(record) {
        this.izaToastWasNew = !!(record && record.isNew);
        return super.onWillSaveRecord(...arguments);
    },

    async onRecordSaved(record) {
        const result = await super.onRecordSaved(...arguments);
        try {
            if (this.izaToastActive()) {
                const status = this.izaToastTracker.diff(record);
                if (status) {
                    this.izaToast.notifyStatus(recordName(record), status.label);
                } else {
                    this.izaToast.notifySave(recordName(record), this.izaToastWasNew);
                }
            }
        } catch (error) {
            console.warn("Action toast skipped:", error);
        }
        this.izaToastWasNew = false;
        return result;
    },
});
