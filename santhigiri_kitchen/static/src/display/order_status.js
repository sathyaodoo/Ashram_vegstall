import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { user } from "@web/core/user";

/** Re-read the tokens when no push arrives (ms), e.g. after a lost connection. */
const REFRESH_INTERVAL = 20000;
/** How long a token that just became ready blinks (ms). */
const FLASH_TIME = 15000;

/**
 * Order Status screen for the pickup counter: tokens of Takeaway, Swiggy and
 * Zomato orders as Preparing, then Ready to collect.
 *
 * - Counter mode: staff tap Picked Up when the order is handed over.
 * - TV mode (params.tv): big tokens only, for the customers' screen.
 */
export class OrderStatusBoard extends Component {
    static template = "santhigiri_kitchen.OrderStatusBoard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.bus = useService("bus_service");
        this.sound = useService("mail.sound_effects");
        this.tv = Boolean(this.props.action?.params?.tv);
        this.state = useState({ orders: [], busy: {}, flash: {}, undo: null });
        this.knownReady = null;
        this.timers = new Set();

        this.onTickets = (payload) => {
            if (payload?.company_id === user.activeCompany?.id) {
                this.load();
            }
        };
        this.bus.subscribe("KITCHEN_TICKETS", this.onTickets);
        this.bus.start();
        this.refresher = setInterval(() => this.load(), REFRESH_INTERVAL);

        onWillStart(() => this.load());
        onWillUnmount(() => {
            this.bus.unsubscribe("KITCHEN_TICKETS", this.onTickets);
            clearInterval(this.refresher);
            for (const timer of this.timers) {
                clearTimeout(timer);
            }
        });
    }

    async load() {
        const orders = await this.orm.call("pos.order", "kitchen_status_board_data", []);
        const ready = new Set(orders.filter((o) => o.state === "ready").map((o) => o.id));
        if (this.knownReady) {
            const fresh = [...ready].filter((id) => !this.knownReady.has(id));
            if (fresh.length) {
                this.sound.play("new-message");
                for (const id of fresh) {
                    this.state.flash[id] = true;
                    const timer = setTimeout(() => {
                        delete this.state.flash[id];
                        this.timers.delete(timer);
                    }, FLASH_TIME);
                    this.timers.add(timer);
                }
            }
        }
        this.knownReady = ready;
        this.state.orders = orders;
    }

    get preparing() {
        return this.state.orders
            .filter((o) => o.state === "preparing")
            .sort((a, b) => (a.create_date < b.create_date ? -1 : 1));
    }

    get ready() {
        return this.state.orders
            .filter((o) => o.state === "ready")
            .sort((a, b) => (a.date_ready < b.date_ready ? 1 : -1));
    }

    async pickedUp(order) {
        if (this.state.busy[order.id]) {
            return;
        }
        this.state.busy[order.id] = true;
        try {
            await this.orm.call("pos.order", "action_kitchen_picked_up", [[order.id]]);
            this.state.undo = order;
        } finally {
            delete this.state.busy[order.id];
            await this.load();
        }
    }

    async undoPickedUp() {
        const order = this.state.undo;
        if (!order) {
            return;
        }
        this.state.undo = null;
        await this.orm.call("pos.order", "action_kitchen_picked_up_undo", [[order.id]]);
        await this.load();
    }
}

registry.category("actions").add("santhigiri_kitchen.order_status", OrderStatusBoard);
