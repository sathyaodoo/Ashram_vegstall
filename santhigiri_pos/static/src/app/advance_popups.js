import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";

const { DateTime } = luxon;

/** Book an advance order: delivery date and time, advance taken now, note. */
export class AdvanceBookingPopup extends Component {
    static template = "santhigiri_pos.AdvanceBookingPopup";
    static components = { Dialog };
    static props = {
        partnerName: String,
        items: Array,
        total: Number,
        getPayload: Function,
        close: Function,
    };

    setup() {
        this.pos = usePos();
        const tomorrow = DateTime.now().plus({ days: 1 }).set({ hour: 10, minute: 0 });
        this.state = useState({
            delivery: tomorrow.toFormat("yyyy-MM-dd'T'HH:mm"),
            amount: "",
            note: "",
        });
    }

    format(amount) {
        return this.pos.env.utils.formatCurrency(amount);
    }

    get amount() {
        const value = parseFloat(String(this.state.amount).replace(",", "."));
        return isNaN(value) ? 0 : value;
    }

    get balance() {
        return this.props.total - this.amount;
    }

    get deliveryDate() {
        const date = DateTime.fromISO(this.state.delivery);
        return date.isValid ? date : false;
    }

    get error() {
        if (!this.deliveryDate) {
            return "Enter the delivery date and time.";
        }
        if (this.amount <= 0) {
            return "Enter the advance the customer pays now.";
        }
        if (this.amount > this.props.total + 0.001) {
            return "The advance cannot be more than the order total.";
        }
        return "";
    }

    confirm() {
        if (this.error) {
            return;
        }
        this.props.getPayload({
            delivery: this.deliveryDate,
            amount: this.amount,
            note: this.state.note.trim(),
        });
        this.props.close();
    }
}

/** Booked advance orders: deliver (settle the balance) or cancel (refund). */
export class AdvanceOrdersPopup extends Component {
    static template = "santhigiri_pos.AdvanceOrdersPopup";
    static components = { Dialog };
    static props = {
        advances: Array,
        getPayload: Function,
        close: Function,
    };

    setup() {
        this.pos = usePos();
        this.state = useState({ search: "" });
    }

    format(amount) {
        return this.pos.env.utils.formatCurrency(amount);
    }

    formatDate(value) {
        return DateTime.fromSQL(value, { zone: "utc" }).toLocal().toFormat("dd/MM/yyyy HH:mm");
    }

    isLate(advance) {
        return DateTime.fromSQL(advance.delivery_date, { zone: "utc" }) < DateTime.now().startOf("day");
    }

    itemsText(advance) {
        return advance.lines.map((l) => `${l.qty} × ${l.name}`).join(", ");
    }

    get advances() {
        const search = this.state.search.trim().toLowerCase();
        if (!search) {
            return this.props.advances;
        }
        return this.props.advances.filter((a) =>
            [a.name, a.partner_name, a.phone, a.booking_ref, this.itemsText(a)]
                .join(" ")
                .toLowerCase()
                .includes(search)
        );
    }

    choose(action, advance) {
        this.props.getPayload({ action, advance });
        this.props.close();
    }
}
