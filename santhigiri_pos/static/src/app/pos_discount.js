import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { serializeDate } from "@web/core/l10n/dates";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";

const { DateTime } = luxon;

/** Discount master: pick a % discount, for the selected item or the whole bill. */
patch(PosStore.prototype, {
    /** Cashier with a manager PIN (or, without PIN login, a POS manager user). */
    discountIsManager() {
        return this.getCashier?.()?._role === "manager";
    },

    /** Discounts valid today at this counter (manager-only ones last, marked). */
    masterDiscounts() {
        const today = serializeDate(DateTime.now());
        return this.models["santhigiri.pos.discount"]
            .filter((d) => (!d.date_from || d.date_from <= today) && (!d.date_to || d.date_to >= today))
            .sort((a, b) => a.sequence - b.sequence || a.id - b.id);
    },

    /** Can this discount go on this line? */
    discountFitsLine(discount, line) {
        if (
            !line ||
            line.isTipLine?.() ||
            line.is_reward_line ||
            line.refunded_orderline_id ||
            line.combo_parent_id ||
            (this.isAdvanceLine && this.isAdvanceLine(line)) ||
            line.getQuantity() <= 0
        ) {
            return false;
        }
        const categories = discount.pos_categ_ids || [];
        if (!categories.length) {
            return true;
        }
        const wanted = new Set(categories.map((c) => c.id));
        for (let categ of line.product_id.pos_categ_ids || []) {
            while (categ) {
                if (wanted.has(categ.id)) {
                    return true;
                }
                categ = categ.parent_id;
            }
        }
        return false;
    },

    applyMasterDiscount(discount, lines) {
        for (const line of lines) {
            line.setDiscount(discount.percent);
            // The reason comes with the discount: nothing more to ask at Payment.
            line.control_reason_id = discount.reason_id || false;
            line.control_note = discount.reason_id ? discount.name : "";
        }
    },

    async openMasterDiscounts() {
        const order = this.getOrder();
        if (!order || order.isRefund) {
            return;
        }
        const discounts = this.masterDiscounts();
        if (!discounts.length) {
            return this.dialog.add(AlertDialog, {
                title: _t("No discounts set up"),
                body: _t("Ask a manager to add them in Point of Sale > Configuration > Discounts."),
            });
        }
        const isManager = this.discountIsManager();
        const selected = order.getSelectedOrderline();
        const discount = await makeAwaitable(this.dialog, SelectionPopup, {
            title: _t("Discount"),
            list: discounts.map((d) => ({
                id: d.id,
                label: `${d.name}: ${d.percent}%`,
                description: [
                    d.apply_on === "order" ? _t("Whole bill") : _t("Selected item"),
                    d.manager_only ? _t("Manager only") : "",
                    d.pos_categ_ids?.length ? d.pos_categ_ids.map((c) => c.name).join(", ") : "",
                ]
                    .filter(Boolean)
                    .join(" · "),
                item: d,
            })),
        });
        if (!discount) {
            return;
        }
        if (discount.manager_only && !isManager) {
            return this.dialog.add(AlertDialog, {
                title: _t("Manager only"),
                body: _t("%s can only be given by a manager. Ask a manager to log in with their PIN.", discount.name),
            });
        }
        let lines;
        if (discount.apply_on === "order") {
            lines = order.getOrderlines().filter((line) => this.discountFitsLine(discount, line));
        } else {
            lines = this.discountFitsLine(discount, selected) ? [selected] : [];
        }
        if (!lines.length) {
            return this.dialog.add(AlertDialog, {
                title: _t("Nothing to discount"),
                body:
                    discount.apply_on === "order"
                        ? _t("No item on this bill can take %s.", discount.name)
                        : _t("Select an item that can take %s first.", discount.name),
            });
        }
        this.applyMasterDiscount(discount, lines);
    },
});
