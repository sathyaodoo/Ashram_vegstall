import { Component, onMounted, onWillUnmount, useRef, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";

/** Minimum digits before looking the customer up. */
const LOOKUP_DIGITS = 10;

/**
 * Takeaway / Dine In customer: phone number and name. A known number shows
 * the customer's name and points; a new one needs a name.
 * Payload: {phone, name, partnerId}.
 */
export class CustomerPhonePopup extends Component {
    static template = "santhigiri_kitchen.CustomerPhonePopup";
    static components = { Dialog };
    static props = {
        title: String,
        lookup: Function,
        startingPhone: { type: String, optional: true },
        startingName: { type: String, optional: true },
        nameOnly: { type: Boolean, optional: true },
        showList: { type: Boolean, optional: true },
        getPayload: Function,
        close: Function,
    };
    static defaultProps = { startingPhone: "", startingName: "", nameOnly: true, showList: false };

    setup() {
        this.state = useState({
            phone: this.props.startingPhone,
            name: this.props.startingName,
            found: null,
            searching: false,
        });
        this.phoneRef = useRef("phone");
        this.lastLookup = "";
        onMounted(() => {
            this.phoneRef.el.focus();
            this.onPhoneInput();
        });
        onWillUnmount(() => clearTimeout(this.timer));
    }

    get digits() {
        return (this.state.phone || "").replace(/\D/g, "");
    }

    get canApply() {
        if (this.state.found) {
            return true;
        }
        const name = this.state.name.trim();
        if (this.digits.length) {
            return this.digits.length >= LOOKUP_DIGITS && Boolean(name);
        }
        // Walk-in without a phone: a name is enough, but no points.
        return this.props.nameOnly && Boolean(name);
    }

    onPhoneInput() {
        clearTimeout(this.timer);
        const digits = this.digits;
        if (digits.length < LOOKUP_DIGITS) {
            this.state.found = null;
            return;
        }
        this.timer = setTimeout(() => this.lookup(digits), 250);
    }

    async lookup(digits) {
        if (digits === this.lastLookup) {
            return;
        }
        this.lastLookup = digits;
        this.state.searching = true;
        try {
            const found = await this.props.lookup(this.state.phone);
            if (this.digits !== digits) {
                return;
            }
            this.state.found = found || null;
            if (found && !this.state.name.trim()) {
                this.state.name = found.name;
            }
        } finally {
            this.state.searching = false;
        }
    }

    onKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            if (this.canApply) {
                this.confirm();
            }
        }
    }

    openList() {
        this.props.getPayload({ list: true });
        this.props.close();
    }

    confirm() {
        this.props.getPayload({
            phone: this.state.phone.trim(),
            name: this.state.name.trim(),
            partnerId: this.state.found?.id || false,
        });
        this.props.close();
    }
}
