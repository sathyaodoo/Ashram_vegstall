import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { user } from "@web/core/user";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";

const { DateTime } = luxon;

/** Re-read tickets when no push arrives (ms), e.g. after a lost connection. */
const REFRESH_INTERVAL = 30000;
/** Waiting time after which a ticket turns amber / red (minutes). */
const LATE_AMBER = 10;
const LATE_RED = 20;

const STATION_NAMES = {
    kitchen: _t("Kitchen"),
    juice: _t("Juice Counter"),
};

/**
 * Station display: the tickets waiters sent from the restaurant POS, moved
 * New -> Preparing -> Ready with one tap. Ready tells the waiter's POS.
 */
export class KitchenDisplay extends Component {
    static template = "santhigiri_kitchen.KitchenDisplay";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.bus = useService("bus_service");
        this.sound = useService("mail.sound_effects");
        this.station = this.props.action.params?.station || "kitchen";
        this.stationName = STATION_NAMES[this.station] || this.station;
        this.state = useState({ tickets: [], now: DateTime.now(), showDone: false, busy: {} });
        this.knownIds = null;

        this.onTickets = (payload) => {
            if (
                payload?.company_id === user.activeCompany?.id &&
                (payload.stations || []).includes(this.station)
            ) {
                this.load();
            }
        };
        this.bus.subscribe("KITCHEN_TICKETS", this.onTickets);
        this.bus.start();
        this.clock = setInterval(() => (this.state.now = DateTime.now()), 15000);
        this.refresher = setInterval(() => this.load(), REFRESH_INTERVAL);

        onWillStart(() => this.load());
        onWillUnmount(() => {
            this.bus.unsubscribe("KITCHEN_TICKETS", this.onTickets);
            clearInterval(this.clock);
            clearInterval(this.refresher);
        });
    }

    async load() {
        const tickets = await this.orm.call("kitchen.ticket", "kitchen_display_data", [this.station]);
        const ids = new Set(tickets.map((t) => t.id));
        if (this.knownIds && tickets.some((t) => t.state === "new" && !this.knownIds.has(t.id))) {
            this.sound.play("new-message");
        }
        this.knownIds = ids;
        this.state.tickets = tickets;
        this.state.now = DateTime.now();
    }

    get openTickets() {
        return this.state.tickets.filter((t) => t.state === "new" || t.state === "preparing");
    }

    get doneTickets() {
        return this.state.tickets
            .filter((t) => t.state === "ready")
            .sort((a, b) => (a.date_ready < b.date_ready ? 1 : -1));
    }

    count(state) {
        return this.state.tickets.filter((t) => t.state === state).length;
    }

    minutesWaiting(ticket) {
        const created = deserializeDateTime(ticket.create_date);
        return Math.max(Math.floor(this.state.now.diff(created, "minutes").minutes), 0);
    }

    lateClass(ticket) {
        const minutes = this.minutesWaiting(ticket);
        if (minutes >= LATE_RED) {
            return "o_kds_late_red";
        }
        return minutes >= LATE_AMBER ? "o_kds_late_amber" : "";
    }

    readyTime(ticket) {
        return ticket.date_ready
            ? formatDateTime(deserializeDateTime(ticket.date_ready), { format: "HH:mm" })
            : "";
    }

    formatQty(qty) {
        return Number.isInteger(qty) ? String(qty) : qty.toFixed(2).replace(/\.?0+$/, "");
    }

    async act(ticket, method) {
        if (this.state.busy[ticket.id]) {
            return;
        }
        this.state.busy[ticket.id] = true;
        try {
            await this.orm.call("kitchen.ticket", method, [[ticket.id]]);
        } finally {
            delete this.state.busy[ticket.id];
            await this.load();
        }
    }
}

registry.category("actions").add("santhigiri_kitchen.display", KitchenDisplay);
