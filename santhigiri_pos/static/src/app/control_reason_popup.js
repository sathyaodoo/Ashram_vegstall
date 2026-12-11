import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";

/**
 * Ask the cashier for a reason (BRS 7.4): one of the configured reasons,
 * plus a note when the reason asks for one.
 */
export class ControlReasonPopup extends Component {
    static template = "santhigiri_pos.ControlReasonPopup";
    static components = { Dialog };
    static props = {
        title: String,
        items: { type: Array, optional: true },
        reasons: Array,
        getPayload: Function,
        close: Function,
    };
    static defaultProps = { items: [] };

    setup() {
        this.state = useState({ reasonId: false, note: "" });
    }

    get selectedReason() {
        return this.props.reasons.find((r) => r.id === this.state.reasonId);
    }

    get canApply() {
        const reason = this.selectedReason;
        return Boolean(reason && (!reason.note_required || this.state.note.trim()));
    }

    selectReason(reason) {
        this.state.reasonId = reason.id;
    }

    confirm() {
        if (!this.canApply) {
            return;
        }
        this.props.getPayload({ reason: this.selectedReason, note: this.state.note.trim() });
        this.props.close();
    }
}
