/** @odoo-module **/

/**
 * Kanban: dragging a card into another column is a status change, and it is
 * the one users make most. It reaches the same model hook as any other save
 * (the drop calls `record.update(changes, { save: true })`), so comparing the
 * card against the snapshot from the last render names the new column exactly
 * as the form would.
 *
 * Kanban registers no onWillSaveRecord hook, so a card saved here always reads
 * as "Saved" rather than "Created" — a quick-created card is not in the
 * snapshot, so it simply has no status to have changed.
 */

import { patch } from "@web/core/utils/patch";
import { KanbanController } from "@web/views/kanban/kanban_controller";
import { onRendered } from "@odoo/owl";

import { StatusTracker, loadedRecords, recordName } from "./record_status";
import { useActionToast } from "./use_action_toast";

patch(KanbanController.prototype, {
    setup() {
        super.setup();
        this.izaToast = useActionToast();
        this.izaToastTracker = new StatusTracker();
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

    onRecordSaved(record) {
        const result = super.onRecordSaved(...arguments);
        try {
            if (this.izaToastActive()) {
                const status = this.izaToastTracker.diff(record);
                if (status) {
                    this.izaToast.notifyStatus(recordName(record), status.label);
                } else {
                    this.izaToast.notifySave(recordName(record), false);
                }
            }
        } catch (error) {
            console.warn("Action toast skipped:", error);
        }
        return result;
    },
});
