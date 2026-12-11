import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";
import { TicketScreen } from "@point_of_sale/app/screens/ticket_screen/ticket_screen";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { TextInputPopup } from "@point_of_sale/app/components/popups/text_input_popup/text_input_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { changesToOrder } from "@point_of_sale/app/models/utils/order_change";
import { ControlReasonPopup } from "./control_reason_popup";

const LINE_CONTROLS = [
    { type: "complimentary", title: _t("Reason for the complimentary items") },
    { type: "discount", title: _t("Reason for the discounts") },
    { type: "price", title: _t("Reason for the changed prices") },
];

patch(PosStore.prototype, {
    controlReasons(type) {
        return this.models["pos.control.reason"].filter((r) => r[`for_${type}`]);
    },

    /** Ask for a reason; returns {reason, note} or false when dismissed. */
    async askControlReason(type, title, items = []) {
        const reasons = this.controlReasons(type);
        if (!reasons.length) {
            this.dialog.add(AlertDialog, {
                title: _t("No reasons set up"),
                body: _t(
                    "Ask a manager to add reasons in Point of Sale > Configuration > Control Reasons."
                ),
            });
            return false;
        }
        const result = await makeAwaitable(this.dialog, ControlReasonPopup, {
            title,
            items,
            reasons,
        });
        return result || false;
    },

    /** Which control a line needs a reason for, or false. */
    lineControlType(line) {
        const order = line.order_id;
        if (order?.isRefund || line.isTipLine() || line.refunded_orderline_id || line.combo_parent_id) {
            return false;
        }
        const discount = line.getDiscount();
        if (discount >= 100) {
            return "complimentary";
        }
        if (discount > (this.config.control_discount_limit || 0)) {
            return "discount";
        }
        const original = line.control_original_price;
        if (original && Math.abs(original - line.price_unit) > 0.0001) {
            return "price";
        }
        return false;
    },

    /** At Payment: a reason for each discount / complimentary item / changed price. */
    async ensureLineControlReasons(order) {
        for (const { type, title } of LINE_CONTROLS) {
            const lines = order
                .getOrderlines()
                .filter((line) => !line.control_reason_id && this.lineControlType(line) === type);
            if (!lines.length) {
                continue;
            }
            const items = lines.map((line) => {
                const detail =
                    type === "price"
                        ? `${this.env.utils.formatCurrency(line.control_original_price)} → ${this.env.utils.formatCurrency(line.price_unit)}`
                        : `${line.getDiscount()}%`;
                return `${line.getQuantity()} × ${line.getFullProductName()} (${detail})`;
            });
            const answer = await this.askControlReason(type, title, items);
            if (!answer) {
                return false;
            }
            for (const line of lines) {
                line.control_reason_id = answer.reason;
                line.control_note = answer.note;
            }
        }
        return true;
    },

    /** Items already sent to the kitchen and now cancelled (not yet re-sent). */
    cancelledSentItems(order, wholeOrder = false) {
        const sent = order.last_order_preparation_change?.lines || {};
        if (!Object.keys(sent).length) {
            return [];
        }
        if (wholeOrder) {
            return Object.values(sent).filter((l) => l.quantity > 0);
        }
        return changesToOrder(order, this.config.preparationCategories, false).cancelled.filter(
            (l) => l.quantity > 0
        );
    },

    /** Ask a void reason for cancelled kitchen items and log them. */
    async ensureVoidReasons(order, wholeOrder = false) {
        const items = this.cancelledSentItems(order, wholeOrder);
        if (!items.length) {
            return true;
        }
        const signature =
            (wholeOrder ? "all|" : "") + items.map((i) => `${i.uuid}:${i.quantity}`).join("|");
        if (order.uiState.controlVoidSignature === signature) {
            return true;
        }
        const answer = await this.askControlReason(
            "void",
            wholeOrder
                ? _t("Reason for cancelling this order (items already sent to the kitchen)")
                : _t("Reason for cancelling items already sent to the kitchen"),
            items.map((i) => `${i.quantity} × ${i.name}`)
        );
        if (!answer) {
            return false;
        }
        const cashier = this.getCashier?.();
        const entries = items.map((i) => ({
            product_id: i.product_id,
            qty: i.quantity,
            order_uuid: order.uuid,
            order_ref: order.pos_reference || order.tracking_number || "",
            employee_id: this.config.module_pos_hr && cashier ? cashier.id : false,
            reason_id: answer.reason.id,
            note: wholeOrder ? [_t("Whole order cancelled"), answer.note].filter(Boolean).join(": ") : answer.note,
        }));
        try {
            await this.data.call("pos.control.log", "log_voids", [this.config.id, entries]);
        } catch {
            this.dialog.add(AlertDialog, {
                title: _t("Not recorded"),
                body: _t("The cancellation could not be recorded. Check the connection and try again."),
            });
            return false;
        }
        order.uiState.controlVoidSignature = signature;
        return true;
    },

    async setDiscountFromUI(line) {
        const result = await super.setDiscountFromUI(...arguments);
        // A new discount needs its reason again.
        line.control_reason_id = false;
        line.control_note = "";
        return result;
    },

    async pay() {
        const order = this.getOrder();
        if (order && !order.isRefund) {
            if (!(await this.ensureVoidReasons(order))) {
                return;
            }
            if (!(await this.ensureLineControlReasons(order))) {
                return;
            }
        }
        return await super.pay(...arguments);
    },

    async sendOrderInPreparationUpdateLastChange(order, opts = {}) {
        if (!opts.cancelled && !(await this.ensureVoidReasons(order))) {
            return false;
        }
        return await super.sendOrderInPreparationUpdateLastChange(...arguments);
    },

    async deleteOrders(orders, serverIds = [], ignoreChange = false) {
        if (!ignoreChange) {
            for (const order of orders) {
                if (order && !(await this.ensureVoidReasons(order, true))) {
                    return false;
                }
            }
        }
        return await super.deleteOrders(...arguments);
    },
});

patch(OrderSummary.prototype, {
    async setLinePrice(line, price) {
        const before = line.price_unit;
        const original = line.control_original_price;
        await super.setLinePrice(...arguments);
        if (line.price_unit !== before && !original) {
            line.control_original_price = before;
        }
        if (line.price_unit !== before) {
            // A new price needs its reason again.
            line.control_reason_id = false;
            line.control_note = "";
        }
    },
});

patch(TicketScreen.prototype, {
    async onDoRefund() {
        const order = this.getSelectedOrder();
        if (!order || !this.getHasItemsToRefund()) {
            return await super.onDoRefund(...arguments);
        }
        const answer = await this.pos.askControlReason(
            "refund",
            _t("Reason for the refund of %s", order.pos_reference || order.name || "")
        );
        if (!answer) {
            return;
        }
        this._controlRefundAnswer = answer;
        try {
            return await super.onDoRefund(...arguments);
        } finally {
            this._controlRefundAnswer = null;
        }
    },

    async addAdditionalRefundInfo(order, destinationOrder) {
        const answer = this._controlRefundAnswer;
        if (answer) {
            destinationOrder.control_refund_reason_id = answer.reason;
            destinationOrder.control_refund_note = answer.note;
        }
        return await super.addAdditionalRefundInfo(...arguments);
    },
});

patch(OrderPaymentValidation.prototype, {
    async isOrderValid(isForceValidate) {
        if (!(await super.isOrderValid(...arguments))) {
            return false;
        }
        return (await this.checkPaymentReferences()) && (await this.checkCustomerCredit());
    },

    /** Card / UPI: the slip or UPI reference, for reconciliation. */
    async checkPaymentReferences() {
        for (const payment of this.order.payment_ids) {
            const method = payment.payment_method_id;
            if (!method.control_require_reference || payment.payment_ref_no || payment.is_change) {
                continue;
            }
            const reference = await makeAwaitable(this.pos.dialog, TextInputPopup, {
                title: _t("%(method)s reference for %(amount)s", {
                    method: method.name,
                    amount: this.pos.env.utils.formatCurrency(payment.getAmount()),
                }),
                placeholder: _t("Card slip / UPI transaction reference"),
            });
            if (!reference || !reference.trim()) {
                return false;
            }
            payment.payment_ref_no = reference.trim();
        }
        return true;
    },

    /** Customer Account: approved customer, within the credit limit. */
    async checkCustomerCredit() {
        const credit = this.order.payment_ids
            .filter((p) => p.payment_method_id.type === "pay_later")
            .reduce((sum, p) => sum + p.getAmount(), 0);
        if (credit <= 0) {
            return true;
        }
        let message;
        try {
            message = await this.pos.data.call("pos.order", "control_check_credit", [
                this.pos.config.id,
                this.order.getPartner()?.id || false,
                credit,
                this.order.uuid,
            ]);
        } catch {
            message = _t("The credit limit could not be checked. Check the connection and try again.");
        }
        if (message) {
            this.pos.dialog.add(AlertDialog, { title: _t("Credit not allowed"), body: message });
            return false;
        }
        return true;
    },
});
