import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { PosStore } from "@point_of_sale/app/services/pos_store";

/** How often to re-read dish availability when no push arrives (ms). */
const REFRESH_INTERVAL = 60000;

patch(PosStore.prototype, {
    async setup() {
        // Dishes left to sell, by product template id, as the server counts
        // them: Ready Food or the station's ingredients, less open orders.
        this.kitchenStock = {};
        await super.setup(...arguments);
    },

    async afterProcessServerData() {
        const result = await super.afterProcessServerData(...arguments);
        if (this.config.is_kitchen_pos) {
            this.data.connectWebSocket("KITCHEN_STOCK", (payload) => {
                this.kitchenStock = payload || {};
            });
            await this.refreshKitchenStock();
            setInterval(() => this.refreshKitchenStock(), REFRESH_INTERVAL);
        }
        return result;
    },

    async refreshKitchenStock() {
        try {
            this.kitchenStock =
                (await this.data.call("pos.config", "kitchen_pos_availability", [this.config.id])) ||
                {};
        } catch {
            // Offline: keep the last known figures.
        }
    },

    /**
     * Portions of a dish still free to sell, or null when the dish is not
     * counted (not a kitchen dish). Lines on this device that the server has
     * not seen yet are taken off here.
     */
    kitchenLeft(productTemplate) {
        const serverLeft = productTemplate && this.kitchenStock[productTemplate.id];
        if (serverLeft === undefined || serverLeft === null) {
            return null;
        }
        let unsynced = 0;
        for (const order of this.models["pos.order"].getAll()) {
            if (order.state !== "draft") {
                continue;
            }
            for (const line of order.lines) {
                if (!line.isSynced && line.product_id?.product_tmpl_id?.id === productTemplate.id) {
                    unsynced += line.qty;
                }
            }
        }
        return Math.max(Math.floor(serverLeft - unsynced + 1e-6), 0);
    },

    async addLineToOrder(vals, order, opts = {}, configure = true) {
        const template =
            typeof vals.product_tmpl_id === "number"
                ? this.data.models["product.template"].get(vals.product_tmpl_id)
                : vals.product_tmpl_id;
        if (!order.preset_id?.is_return && this.kitchenLeft(template) === 0) {
            this.dialog.add(AlertDialog, {
                title: _t("Sold out"),
                body: _t("%s is sold out. Check with the kitchen or offer another dish.", template.display_name),
            });
            return;
        }
        return await super.addLineToOrder(...arguments);
    },
});
