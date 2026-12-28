/** @odoo-module */
// Same barcode, batches with different MRPs (and rates): when the batches in
// stock differ, the cashier taps the MRP printed on the pack. The line is
// billed at that batch's rate, never above its MRP, and the stock is taken
// from that batch (server: stock.move._add_mls_related_to_order).
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";

const CACHE_MS = 60 * 1000;

patch(PosStore.prototype, {
    async supermarketBatches(product) {
        this._supermarketBatchCache ||= new Map();
        const cached = this._supermarketBatchCache.get(product.id);
        if (cached && Date.now() - cached.at < CACHE_MS) {
            return cached.groups;
        }
        try {
            const groups = await this.data.call("product.product", "supermarket_pos_batches", [
                product.id,
                this.config.id,
            ]);
            this._supermarketBatchCache.set(product.id, { at: Date.now(), groups });
            return groups;
        } catch {
            return []; // offline: the item's usual rate
        }
    },

    /** The batch the customer holds: false = usual rate, null = cancelled. */
    async supermarketPickBatch(product) {
        const groups = await this.supermarketBatches(product);
        if (!groups.length) {
            return false;
        }
        if (groups.length === 1) {
            // One MRP and rate on the shelf: no question, stock by expiry.
            return { ...groups[0], lot_id: 0 };
        }
        const fmt = (amount) => this.env.utils.formatCurrency(amount);
        const choice = await makeAwaitable(this.dialog, SelectionPopup, {
            title: _t("%s: which MRP is printed on the pack?", product.display_name),
            list: groups.map((group, index) => ({
                id: index,
                label: group.mrp
                    ? _t("MRP %(mrp)s, sells at %(rate)s", { mrp: fmt(group.mrp), rate: fmt(group.sells) })
                    : _t("Sells at %s", fmt(group.sells)),
                description: _t("Batch %(batch)s: %(qty)s in stock%(expiry)s", {
                    batch: group.lot_name,
                    qty: Math.round(group.qty * 1000) / 1000,
                    expiry: group.expiry ? ", " + _t("expires %s", group.expiry) : "",
                }),
                item: group,
            })),
        });
        return choice || null;
    },

    async addLineToOrder(vals, order, opts = {}, configure = true) {
        const product = vals.product_id || vals.product_tmpl_id?.product_variant_ids?.[0];
        if (
            this.config.is_supermarket_pos &&
            product?.tracking === "lot" &&
            !("price_unit" in vals) &&
            !vals.refunded_orderline_id &&
            !order?.preset_id?.is_return &&
            !vals.supermarket_mrp
        ) {
            const choice = await this.supermarketPickBatch(product);
            if (choice === null) {
                return;
            }
            if (choice) {
                vals = { ...vals, supermarket_lot_ref: choice.lot_id || 0, supermarket_mrp: choice.mrp || 0 };
                this._supermarketPendingBatch = choice;
            }
        }
        try {
            return await super.addLineToOrder(vals, order, opts, configure);
        } finally {
            this._supermarketPendingBatch = null;
        }
    },

    handlePriceUnit(values, order, price_unit) {
        super.handlePriceUnit(...arguments);
        const batch = this._supermarketPendingBatch;
        if (batch && price_unit === undefined) {
            let price = batch.override_unit || values.price_unit;
            if (batch.cap_unit && price > batch.cap_unit) {
                price = batch.cap_unit;
            }
            values.price_unit = price;
            // Batch rate: not reset by the price list.
            values.price_type = "manual";
        }
    },
});

patch(PosOrderline.prototype, {
    canBeMergedWith(orderline) {
        if (this.supermarket_mrp || orderline.supermarket_mrp) {
            return (
                this.getProduct().id === orderline.getProduct().id &&
                (this.supermarket_lot_ref || 0) === (orderline.supermarket_lot_ref || 0) &&
                this.currency.isZero(this.price_unit - orderline.price_unit) &&
                this.getDiscount() === orderline.getDiscount() &&
                this.getNote() === orderline.getNote() &&
                (this.getCustomerNote() || "") === (orderline.getCustomerNote() || "") &&
                !this.refunded_orderline_id &&
                !orderline.isPartOfCombo()
            );
        }
        return super.canBeMergedWith(...arguments);
    },
});
