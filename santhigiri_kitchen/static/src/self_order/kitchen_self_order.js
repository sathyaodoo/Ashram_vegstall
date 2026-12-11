import { patch } from "@web/core/utils/patch";
import { rpc } from "@web/core/network/rpc";
import { SelfOrder } from "@pos_self_order/app/services/self_order_service";
import { ProductListPage } from "@pos_self_order/app/pages/product_list_page/product_list_page";

/** Re-read dish availability when no push arrives (ms). */
const REFRESH_INTERVAL = 60000;

patch(SelfOrder.prototype, {
    async setup() {
        // Dishes left to sell, by product template id, as the restaurant POS
        // counts them. Empty for a POS that is not linked to the kitchen.
        this.kitchenStock = {};
        await super.setup(...arguments);
        if (this.config.is_kitchen_pos) {
            this.data.connectWebSocket("KITCHEN_STOCK", (payload) => {
                this.kitchenStock = payload || {};
            });
            await this.refreshKitchenStock();
            setInterval(() => this.refreshKitchenStock(), REFRESH_INTERVAL);
        }
    },

    async refreshKitchenStock() {
        try {
            this.kitchenStock =
                (await rpc("/santhigiri_kitchen/self_order/availability", {
                    access_token: this.access_token,
                })) || {};
        } catch {
            // Offline: keep the last known figures; the server checks again.
        }
    },

    kitchenSoldOut(productTemplate) {
        const left = productTemplate && this.kitchenStock[productTemplate.id];
        return left !== undefined && left !== null && left <= 0;
    },

    isLineProductAvailable(line) {
        return (
            super.isLineProductAvailable(line) &&
            !this.kitchenSoldOut(line.product_id?.product_tmpl_id)
        );
    },
});

patch(ProductListPage.prototype, {
    isProductAvailable(product) {
        return super.isProductAvailable(product) && !this.selfOrder.kitchenSoldOut(product);
    },
});
