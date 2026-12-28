import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { onMounted } from "@odoo/owl";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { TicketScreen } from "@point_of_sale/app/screens/ticket_screen/ticket_screen";
import { AdvanceOrdersPopup } from "./advance_popups";

const { DateTime } = luxon;

/**
 * Advance orders due today: listed at the top of the POS Orders screen
 * (with Deliver), and announced when the POS opens and when the morning
 * reminder runs on the server.
 */
patch(PosStore.prototype, {
    async afterProcessServerData() {
        const result = await super.afterProcessServerData(...arguments);
        this.advanceToday = [];
        if (this.config.advance_product_id) {
            this.data.connectWebSocket("SANTHIGIRI_ADVANCE_TODAY", () => this.advanceLoadToday(true));
            this.advanceLoadToday(true);
        }
        return result;
    },

    async advanceLoadToday(announce = false) {
        if (!this.config.advance_product_id) {
            return;
        }
        try {
            this.advanceToday = await this.data.call("pos.advance.order", "pos_today", [this.config.id]);
        } catch {
            return; // offline: keep the last list
        }
        if (announce && this.advanceToday.length) {
            const late = this.advanceToday.filter((a) => a.late).length;
            this.notification.add(
                late
                    ? _t("%(count)s advance orders to deliver today (%(late)s late). See Orders.", {
                          count: this.advanceToday.length,
                          late,
                      })
                    : _t("%s advance orders to deliver today. See Orders.", this.advanceToday.length),
                { title: _t("Advance Orders"), type: "warning", sticky: true }
            );
        }
    },

    async advanceDeliverToday(advance) {
        await this.deliverAdvanceOrder(advance);
        const order = this.getOrder();
        if (order?.advance_data) {
            this.navigate("ProductScreen", { orderUuid: order.uuid });
        }
    },
});

patch(TicketScreen.prototype, {
    setup() {
        super.setup(...arguments);
        onMounted(() => this.pos.advanceLoadToday());
    },
    advanceTime(advance) {
        const local = DateTime.fromSQL(advance.delivery_date, { zone: "utc" }).toLocal();
        return advance.late ? local.toFormat("dd/MM HH:mm") : local.toFormat("HH:mm");
    },
    advanceItems(advance) {
        return advance.lines.map((l) => `${l.qty} × ${l.name}`).join(", ");
    },
});

patch(AdvanceOrdersPopup.prototype, {
    isToday(advance) {
        return DateTime.fromSQL(advance.delivery_date, { zone: "utc" }).toLocal().hasSame(DateTime.now(), "day");
    },
});
