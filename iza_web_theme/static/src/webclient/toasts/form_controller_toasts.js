/** @odoo-module **/

/**
 * Form views: announce created / saved, and status changes however they were
 * triggered.
 *
 * Saves are caught through the model's own save hooks, so the toast reflects
 * what the server accepted rather than what the user clicked.
 *
 * Status changes are read off the rendered record instead of the save
 * payload, because most of them never go through a save at all: a workflow
 * button runs a Python method and reloads the record. Watching what is on
 * screen catches the button, the reload, and the plain edit alike, without
 * knowing anything about the model.
 */

import { patch } from "@web/core/utils/patch";
import { FormController } from "@web/views/form/form_controller";
import { onRendered } from "@odoo/owl";

import { findStatusField, readStatus, recordName } from "./record_status";
import { useActionToast } from "./use_action_toast";

patch(FormController.prototype, {
    setup() {
        super.setup();
        this.izaToast = useActionToast();
        this.izaToastBaseline = null;
        this.izaToastWasNew = false;
        onRendered(() => {
            try {
                this.izaToastTrackStatus();
            } catch (error) {
                // This runs on every render of every form: a throw here would
                // take the whole view down with it.
                console.warn("Action toast status check skipped:", error);
            }
        });
    },

    /**
     * Dialogs are left out: a form in a dialog is nearly always a wizard, and
     * the ones that are not (a record opened from a list of sub-records) are
     * saved again by the form behind them, which would say it twice.
     */
    izaToastActive() {
        const root = this.model && this.model.root;
        if (!root || this.env.inDialog) {
            return false;
        }
        return this.izaToast.isEnabled(root.resModel);
    },

    izaToastStatusField() {
        const fieldNodes = this.archInfo && this.archInfo.fieldNodes;
        return findStatusField(this.model.root, fieldNodes);
    },

    izaToastName(record) {
        return recordName(record || this.model.root) || this.displayName() || "";
    },

    /** Runs on every render; announces a status that moved since the last one. */
    izaToastTrackStatus() {
        if (!this.izaToastActive()) {
            this.izaToastBaseline = null;
            return;
        }
        const root = this.model.root;
        // While the record is new or being edited its status is only a
        // proposal. Returning early also *keeps* the previous baseline, which
        // is what lets the change be announced once the save lands.
        if (root.isNew || root.dirty) {
            return;
        }
        const field = this.izaToastStatusField();
        const status = field ? readStatus(root, field) : null;
        const previous = this.izaToastBaseline;
        if (
            previous &&
            previous.resId === root.resId &&
            previous.field === field &&
            status &&
            previous.value !== status.value &&
            status.label
        ) {
            this.izaToast.notifyStatus(this.izaToastName(), status.label);
        }
        this.izaToastBaseline = {
            resId: root.resId,
            field,
            value: status ? status.value : undefined,
        };
    },

    async onWillSaveRecord(record, changes) {
        // isNew is only true before the save; afterwards there is no way to
        // tell a create from an update.
        this.izaToastWasNew = !!(record && record.isNew);
        return super.onWillSaveRecord(...arguments);
    },

    async onRecordSaved(record, changes) {
        const result = await super.onRecordSaved(...arguments);
        try {
            if (this.izaToastActive()) {
                const field = this.izaToastStatusField();
                // A record being created has no earlier status, so its status
                // cannot have "changed" - and the render tracker stays silent
                // for it precisely because the record id is new. Without the
                // isNew guard the create is suppressed here and announced
                // nowhere: `_getChanges()` on a new record returns every value
                // being written, the default `state` among them, so this test
                // would otherwise be true for every single create.
                const statusChanged = !!(
                    !this.izaToastWasNew &&
                    field &&
                    changes &&
                    Object.prototype.hasOwnProperty.call(changes, field)
                );
                // For an existing record a status change IS announced by the
                // render tracker, with the new status spelled out. Saying
                // "Saved" as well would be two notes for one action.
                if (!statusChanged) {
                    this.izaToast.notifySave(
                        this.izaToastName(record),
                        this.izaToastWasNew
                    );
                }
            }
        } catch (error) {
            // Feedback must never be able to break a save.
            console.warn("Action toast skipped:", error);
        }
        this.izaToastWasNew = false;
        return result;
    },
});
