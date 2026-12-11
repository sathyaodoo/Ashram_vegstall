import { patch } from "@web/core/utils/patch";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";

patch(OrderSummary.prototype, {
    /**
     * "Release table" on a table whose dishes were sent and then removed:
     * ask the cancellation reason before the screen is blocked.
     */
    async unbookTable() {
        if (!(await this.pos.ensureVoidReasons(this.pos.getOrder(), true))) {
            return;
        }
        return await super.unbookTable(...arguments);
    },
});
