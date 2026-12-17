import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { serializeDateTime } from "@web/core/l10n/dates";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { AdvanceBookingPopup, AdvanceOrdersPopup } from "./advance_popups";

/**
 * Advance orders, all in the POS (no Sales Order).
 *
 * Booking: the items rung up are kept on the advance order (server) and the
 * bill becomes one "Advance Payment" line for the amount paid now.
 * Delivery: the items come back on a new bill with the advance taken off
 * (-advance line); the customer pays the balance.
 * Cancel: a bill of -advance pays the advance back, with a refund reason.
 *
 * The bill carries what to do in ``advance_data``; the server acts on it
 * when the bill is paid (pos.order._advance_process).
 */

patch(PosOrder.prototype, {
    removeOrderline(line) {
        const wasAdvance = this.config?.advance_product_id?.id === line?.product_id?.id;
        const result = super.removeOrderline(...arguments);
        if (wasAdvance && !this.lines.some((l) => l.product_id?.id === line.product_id.id)) {
            // The bill is no longer an advance booking / delivery / refund.
            this.advance_data = false;
        }
        return result;
    },
});

patch(PosStore.prototype, {
    advanceAlert(body, title = _t("Advance Order")) {
        this.dialog.add(AlertDialog, { title, body });
    },

    /** Points: recount now the bill holds only what is paid (no stale points). */
    async advanceRefreshPoints() {
        if (typeof this.updatePrograms === "function") {
            await this.updatePrograms();
        }
    },

    isAdvanceLine(line) {
        return Boolean(
            this.config.advance_product_id && line.product_id?.id === this.config.advance_product_id.id
        );
    },

    /** Actions > Advance Order: book the items rung up, take the advance now. */
    async bookAdvanceOrder() {
        const order = this.getOrder();
        const product = this.config.advance_product_id;
        if (!order || !product) {
            return;
        }
        const items = order.getOrderlines().filter((line) => !this.isAdvanceLine(line));
        if (order.advance_data || order.getOrderlines().some((line) => this.isAdvanceLine(line))) {
            return this.advanceAlert(_t("This bill is already an advance order. Finish it, or delete it."));
        }
        if (!items.length) {
            return this.advanceAlert(_t("Ring up the items of the order first."));
        }
        if (order.isRefund || items.some((line) => line.qty <= 0)) {
            return this.advanceAlert(_t("Refunds and returned items cannot go on an advance order."));
        }
        if (items.some((line) => line.combo_parent_id || line.combo_line_ids?.length)) {
            return this.advanceAlert(_t("Combos cannot go on an advance order: ring up the items one by one."));
        }
        if (Object.keys(order.last_order_preparation_change?.lines || {}).length) {
            return this.advanceAlert(
                _t("Items already sent to the kitchen cannot go on an advance order. Start a new order for it.")
            );
        }
        if (!order.getPartner()) {
            return this.advanceAlert(
                _t("Choose the customer first (Customer button): the balance is collected from them on delivery.")
            );
        }
        // Discounts / changed prices: their reasons now, kept with the items.
        if (!(await this.ensureLineControlReasons(order))) {
            return;
        }
        const result = await makeAwaitable(this.dialog, AdvanceBookingPopup, {
            partnerName: order.getPartner().name,
            items: items.map(
                (line) =>
                    `${line.getQuantity()} × ${line.getFullProductName()}  ${this.env.utils.formatCurrency(line.priceIncl)}`
            ),
            total: order.priceIncl,
        });
        if (!result) {
            return;
        }
        const total = order.priceIncl;
        const fmt = (amount) => this.env.utils.formatCurrency(amount);
        const booking = {
            action: "book",
            delivery_date: serializeDateTime(result.delivery),
            note: result.note,
            lines: items.map((line) => ({
                product_id: line.product_id.id,
                qty: line.getQuantity(),
                price_unit: line.price_unit,
                discount: line.getDiscount(),
                note: line.getCustomerNote() || "",
                control_reason_id: line.control_reason_id?.id || false,
                control_note: line.control_note || "",
            })),
            // What the advance receipt prints (the server ignores it).
            receipt: {
                items: items.map((line) => ({
                    name: line.getFullProductName(),
                    qty: line.getQuantity(),
                    amount: line.priceIncl,
                })),
                total,
                advance: result.amount,
                balance: total - result.amount,
                delivery: result.delivery.toFormat("dd/MM/yyyy HH:mm"),
            },
        };
        const summary = [
            items.map((line) => `${line.getQuantity()} × ${line.getFullProductName()}`).join(", "),
            _t("Delivery %s", result.delivery.toFormat("dd/MM/yyyy HH:mm")),
            _t("Total %(total)s, balance on delivery %(balance)s", {
                total: fmt(total),
                balance: fmt(total - result.amount),
            }),
        ].join(" · ");
        for (const line of [...items]) {
            order.removeOrderline(line);
        }
        const advanceLine = await this.addLineToOrder(
            { product_id: product, product_tmpl_id: product.product_tmpl_id, price_unit: result.amount, qty: 1 },
            order,
            { merge: false },
            false
        );
        if (!advanceLine) {
            return;
        }
        advanceLine.setCustomerNote(summary);
        order.advance_data = JSON.stringify(booking);
        await this.advanceRefreshPoints();
        return await this.pay();
    },

    /** Actions > Advance Orders: deliver (balance) or cancel (refund the advance). */
    async openAdvanceOrders() {
        let advances;
        try {
            advances = await this.data.call("pos.advance.order", "pos_list", [this.config.id]);
        } catch {
            return this.advanceAlert(_t("The advance orders could not be loaded. Check the connection."));
        }
        const choice = await makeAwaitable(this.dialog, AdvanceOrdersPopup, { advances });
        if (!choice) {
            return;
        }
        if (choice.action === "settle") {
            return await this.deliverAdvanceOrder(choice.advance);
        }
        return await this.cancelAdvanceOrder(choice.advance);
    },

    /** An empty bill for the advance order's customer. */
    async advanceNewBill(advance) {
        let order = this.getOrder();
        if (!order || !order.isEmpty() || order.advance_data) {
            order = this.addNewOrder();
        }
        let partner = this.models["res.partner"].get(advance.partner_id);
        if (!partner) {
            partner = (await this.data.read("res.partner", [advance.partner_id]))?.[0];
        }
        if (partner) {
            order.setPartner(partner);
        }
        return order;
    },

    async deliverAdvanceOrder(advance) {
        const product = this.config.advance_product_id;
        const missing = advance.lines.filter((l) => !this.models["product.product"].get(l.product_id));
        if (missing.length) {
            return this.advanceAlert(
                _t("%s is not sold at this counter: deliver this order at the counter that sells it.",
                    missing.map((l) => l.name).join(", "))
            );
        }
        const order = await this.advanceNewBill(advance);
        const added = [];
        for (const item of advance.lines) {
            const variant = this.models["product.product"].get(item.product_id);
            const line = await this.addLineToOrder(
                {
                    product_id: variant,
                    product_tmpl_id: variant.product_tmpl_id,
                    qty: item.qty,
                    price_unit: item.price_unit,
                    discount: item.discount,
                },
                order,
                { merge: false },
                false
            );
            if (!line) {
                // Sold out (kitchen) or refused: leave nothing half-loaded.
                for (const done of added) {
                    order.removeOrderline(done);
                }
                return;
            }
            if (item.note) {
                line.setCustomerNote(item.note);
            }
            if (item.control_reason_id) {
                line.control_reason_id = this.models["pos.control.reason"].get(item.control_reason_id);
                line.control_note = item.control_note;
            }
            added.push(line);
        }
        const advanceLine = await this.addLineToOrder(
            {
                product_id: product,
                product_tmpl_id: product.product_tmpl_id,
                price_unit: advance.advance_amount,
                qty: -1,
            },
            order,
            { merge: false },
            false
        );
        advanceLine?.setCustomerNote(
            _t("Advance paid on %(ref)s (%(receipt)s)", { ref: advance.name, receipt: advance.booking_ref })
        );
        order.advance_data = JSON.stringify({
            action: "settle",
            id: advance.id,
            receipt: { ref: advance.name, booking_ref: advance.booking_ref, advance: advance.advance_amount },
        });
        await this.advanceRefreshPoints();
    },

    async cancelAdvanceOrder(advance) {
        const fmt = (amount) => this.env.utils.formatCurrency(amount);
        const answer = await this.askControlReason(
            "refund",
            _t("Cancel %(ref)s and pay back the advance of %(amount)s", {
                ref: advance.name,
                amount: fmt(advance.advance_amount),
            }),
            [`${advance.partner_name} · ${advance.lines.map((l) => `${l.qty} × ${l.name}`).join(", ")}`]
        );
        if (!answer) {
            return;
        }
        const product = this.config.advance_product_id;
        const order = await this.advanceNewBill(advance);
        const line = await this.addLineToOrder(
            {
                product_id: product,
                product_tmpl_id: product.product_tmpl_id,
                price_unit: advance.advance_amount,
                qty: -1,
            },
            order,
            { merge: false },
            false
        );
        if (!line) {
            return;
        }
        line.setCustomerNote(
            _t("Advance refunded: %(ref)s cancelled (%(receipt)s)", {
                ref: advance.name,
                receipt: advance.booking_ref,
            })
        );
        order.advance_data = JSON.stringify({
            action: "cancel",
            id: advance.id,
            reason_id: answer.reason.id,
            note: answer.note,
            receipt: { ref: advance.name, booking_ref: advance.booking_ref, advance: advance.advance_amount },
        });
        await this.advanceRefreshPoints();
        return await this.pay();
    },
});
