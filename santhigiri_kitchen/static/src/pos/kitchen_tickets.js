import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { PosConfig } from "@point_of_sale/app/models/pos_config";
import { changesToOrder } from "@point_of_sale/app/models/utils/order_change";

patch(PosConfig.prototype, {
    /**
     * A kitchen POS sends every menu section to the station displays, so the
     * restaurant "Send" button appears without a kitchen printer. The server
     * keeps the dishes and routes them to the Kitchen or the Juice Counter.
     */
    get preparationCategories() {
        const categories = super.preparationCategories;
        if (this.is_kitchen_pos) {
            for (const category of this.models["pos.category"].getAll()) {
                categories.add(category.id);
            }
        }
        return categories;
    },
});

patch(PosStore.prototype, {
    async afterProcessServerData() {
        const result = await super.afterProcessServerData(...arguments);
        if (this.config.is_kitchen_pos) {
            this.data.connectWebSocket("KITCHEN_READY", (payload) => this.onKitchenReady(payload));
            this.data.connectWebSocket("KITCHEN_SELF_ORDER", (payload) =>
                this.onKitchenSelfOrder(payload)
            );
        }
        return result;
    },

    onKitchenReady(payload) {
        if (!payload) {
            return;
        }
        this.notification.add(payload.items, {
            title: _t("%(name)s: ready at the %(station)s", payload),
            type: "success",
            sticky: true,
        });
        this.sound?.play("bell");
    },

    /**
     * "Get QR Codes": print the table QR codes here instead of sending the
     * tables to odoo.com's QR stand shop.
     */
    async redirectToQrForm() {
        if (!this.config.is_kitchen_pos) {
            return await super.redirectToQrForm(...arguments);
        }
        return await this.env.services.report.doAction("santhigiri_kitchen.action_report_table_qr", [
            this.config.id,
        ]);
    },

    onKitchenSelfOrder(payload) {
        if (!payload) {
            return;
        }
        const where = [payload.name, payload.floor].filter(Boolean).join(" · ");
        this.notification.add(payload.items, {
            title: payload.cancelled
                ? _t("QR order cancelled by the customer: %s", where)
                : _t("New QR order: %s (sent to the kitchen)", where),
            type: payload.cancelled ? "warning" : "info",
            sticky: true,
        });
        this.sound?.play("bell");
    },

    /**
     * Dishes moved to another bill (split bill, merged or unmerged tables)
     * were already sent: remember the move, and tell the server once both
     * bills are saved so the kitchen tickets follow the dishes.
     */
    handlePreparationHistory(srcPrep, destPrep, srcLine, destLine, qty) {
        const result = super.handlePreparationHistory(...arguments);
        if (this.config.is_kitchen_pos && srcLine?.uuid && destLine?.uuid && qty > 0) {
            this.kitchenLineMoves ||= [];
            this.kitchenLineMoves.push({ from: srcLine.uuid, to: destLine.uuid, qty });
        }
        return result;
    },

    async syncAllOrders(options = {}) {
        const result = await super.syncAllOrders(...arguments);
        await this.flushKitchenLineMoves();
        return result;
    },

    async flushKitchenLineMoves() {
        if (!this.kitchenLineMoves?.length) {
            return;
        }
        const moves = this.kitchenLineMoves.splice(0);
        try {
            // Moves to a bill not saved yet come back, for the next sync.
            const pending = await this.data.call("pos.order", "kitchen_lines_moved", [moves]);
            this.kitchenLineMoves.push(...pending);
        } catch (error) {
            this.kitchenLineMoves.unshift(...moves);
            console.warn("Kitchen display: moved dishes not recorded yet", error);
        }
    },

    async sendOrderInPreparation(order, opts = {}) {
        if (this.config.is_kitchen_pos && !(await this.sendKitchenTickets(order, opts))) {
            // Not sent: keep the changes pending so the waiter can send again.
            return false;
        }
        return await super.sendOrderInPreparation(...arguments);
    },

    /**
     * Post the order's unsent changes to the station displays. The server
     * compares the saved order with the tickets already sent, so the order
     * is saved first.
     */
    async sendKitchenTickets(order, opts = {}) {
        const change = changesToOrder(order, this.config.preparationCategories, opts.cancelled);
        if (!change.new.length && !change.cancelled.length && !change.noteUpdate.length) {
            return true;
        }
        try {
            await this.syncAllOrders({ orders: [order], throw: true });
            await this.data.call("pos.order", "kitchen_send", [
                [order.id],
                {
                    cancel_all: Boolean(opts.cancelled),
                    internal_note: change.internal_note || "",
                    general_customer_note: change.general_customer_note || "",
                },
            ]);
            return true;
        } catch (error) {
            this.notification.add(
                _t("The order could not reach the kitchen display. Check the connection and send it again."),
                { type: "danger", sticky: true }
            );
            console.warn("Kitchen display: send failed", error);
            return false;
        }
    },
});
