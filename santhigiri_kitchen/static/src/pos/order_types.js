import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { TextInputPopup } from "@point_of_sale/app/components/popups/text_input_popup/text_input_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { CustomerPhonePopup } from "./customer_phone_popup";

/**
 * Restaurant order types (Odoo "presets"): Dine In, Takeaway, Swiggy, Zomato.
 *
 * - Takeaway adds the dishes' parcel charges on one "Parcel Charges" line.
 * - Swiggy / Zomato ask the platform's order number, put the platform on the
 *   order as the customer and offer only their own payment method.
 * - Counter orders (no table) go to the kitchen when they are paid.
 */

patch(PosOrder.prototype, {
    setPreset(preset) {
        const previous = this.preset_id;
        super.setPreset(...arguments);
        if (previous && previous.id !== preset?.id) {
            // Leaving Swiggy / Zomato: its customer and order number go too.
            const platform = previous.kitchen_partner_id;
            if (platform && this.partner_id?.id === platform.id) {
                this.partner_id = false;
                this.updatePricelistAndFiscalPosition(false);
            }
            if (previous.kitchen_online && !preset?.kitchen_online) {
                if (this.floating_order_name?.startsWith(previous.name)) {
                    this.floating_order_name = false;
                }
                this.online_order_ref = false;
            }
        }
        if (preset?.kitchen_partner_id && this.partner_id?.id !== preset.kitchen_partner_id.id) {
            this.setPartner(preset.kitchen_partner_id);
            // The platform pays out against the POS bills: no invoice.
            this.setToInvoice(false);
        }
        this.kitchenSyncParcel();
    },

    removeOrderline(line) {
        const isParcel = this.kitchenIsParcelLine(line);
        const result = super.removeOrderline(...arguments);
        if (!isParcel) {
            this.kitchenSyncParcel();
        }
        return result;
    },

    kitchenIsParcelLine(line) {
        const product = this.config?.parcel_product_id;
        return Boolean(product && line?.product_id?.id === product.id);
    },

    /** Parcel charges due on this order: each dish's charge × its quantity. */
    get kitchenParcelAmount() {
        const preset = this.preset_id;
        if (!preset?.kitchen_parcel || preset.is_return) {
            return 0;
        }
        let amount = 0;
        for (const line of this.lines) {
            if (this.kitchenIsParcelLine(line) || line.combo_parent_id || line.qty <= 0) {
                continue;
            }
            amount += line.qty * (line.product_id?.product_tmpl_id?.parcel_charge || 0);
        }
        return this.currency ? this.currency.round(amount) : Math.round(amount * 100) / 100;
    },

    /** Keep one "Parcel Charges" line matching the dishes on the order. */
    kitchenSyncParcel() {
        const product = this.config?.parcel_product_id;
        if (!product || this.finalized || this.state !== "draft" || this.uiState?.kitchenParcelBusy) {
            return;
        }
        this.uiState.kitchenParcelBusy = true;
        try {
            const amount = this.kitchenParcelAmount;
            const [line, ...extra] = this.lines.filter((l) => this.kitchenIsParcelLine(l));
            for (const duplicate of extra) {
                duplicate.delete();
            }
            if (amount <= 0) {
                line?.delete();
                return;
            }
            if (line) {
                if (line.qty !== 1) {
                    line.setQuantity(1, true);
                }
                if (Math.abs(line.price_unit - amount) > 0.001) {
                    line.setUnitPrice(amount);
                }
                return;
            }
            const selected = this.getSelectedOrderline();
            this.models["pos.order.line"].create({
                order_id: this,
                product_id: product,
                qty: 1,
                price_unit: amount,
                price_type: "manual",
                price_extra: 0,
                tax_ids: product.product_tmpl_id.taxes_id.map((tax) => ["link", tax]),
            });
            // The cashier keeps working on the dish they had selected.
            if (selected) {
                this.selectOrderline(selected);
            }
        } finally {
            this.uiState.kitchenParcelBusy = false;
        }
    },
});

patch(PosOrderline.prototype, {
    setQuantity(quantity, keep_price) {
        const result = super.setQuantity(...arguments);
        const order = this.order_id;
        if (order?.kitchenSyncParcel && !order.kitchenIsParcelLine(this)) {
            order.kitchenSyncParcel();
        }
        return result;
    },
});

patch(PosStore.prototype, {
    async selectPreset(preset = false, order = this.getOrder()) {
        const result = await super.selectPreset(...arguments);
        // The name popup may have switched to another order.
        const current = this.getOrder();
        if (current?.preset_id?.kitchen_online && !current.online_order_ref) {
            await this.askOnlineOrderRef(current);
        }
        return result;
    },

    /**
     * Takeaway: phone number and name instead of Odoo's name-only popup. The
     * phone number finds (or registers) the customer, who earns points.
     */
    async handleSelectNamePreset(order) {
        if (!this.config.is_kitchen_pos || !this.config.module_pos_restaurant) {
            return await super.handleSelectNamePreset(...arguments);
        }
        if (order.table_id || order.floating_order_name) {
            return;
        }
        if (order.getPartner() && !order.preset_id?.kitchen_partner_id) {
            order.floating_order_name = order.getPartner().name;
            return;
        }
        await this.kitchenAskCustomer(order);
    },

    /** The Customer button on the restaurant POS: by phone number first. */
    async kitchenSelectCustomer() {
        const order = this.getOrder();
        if (!this.config.is_kitchen_pos || !order || order.preset_id?.kitchen_partner_id) {
            return await this.selectPartner();
        }
        const result = await this.kitchenAskCustomer(order, { showList: true, nameOnly: false });
        if (result === "list") {
            return await this.selectPartner();
        }
        return result;
    },

    /**
     * Ask phone + name and put the customer on the order. Returns the
     * partner, "list" when the cashier wants the customer list, or false.
     */
    async kitchenAskCustomer(order, { showList = false, nameOnly = true } = {}) {
        const partner = order.getPartner();
        const payload = await makeAwaitable(this.dialog, CustomerPhonePopup, {
            title: _t("Customer"),
            lookup: (phone) => this.data.call("res.partner", "kitchen_lookup_customer", [phone]),
            startingPhone: partner?.phone || "",
            startingName: order.floating_order_name || partner?.name || "",
            nameOnly,
            showList,
        });
        if (!payload) {
            return false;
        }
        if (payload.list) {
            return "list";
        }
        if (!payload.phone) {
            // Walk-in without a phone number: the name for the kitchen only.
            order.floating_order_name = payload.name;
            return false;
        }
        const partnerId =
            payload.partnerId ||
            (await this.data.call("res.partner", "kitchen_find_or_create_customer", [
                payload.phone,
                payload.name,
            ]));
        let customer = this.models["res.partner"].get(partnerId);
        if (!customer) {
            await this.data.callRelated("res.partner", "get_new_partner", [
                this.config.id,
                [["id", "=", partnerId]],
                0,
            ]);
            customer = this.models["res.partner"].get(partnerId);
        }
        if (!customer) {
            return false;
        }
        order.setPartner(customer);
        if (!order.table_id) {
            order.floating_order_name = payload.name || customer.name;
        }
        // Loyalty: load the customer's card now, so points and rewards show
        // even when the items were rung up before the customer was given.
        if (this.updatePrograms) {
            await this.updatePrograms();
        }
        return customer;
    },

    /** Ask the Swiggy / Zomato order number. Returns true when given. */
    async askOnlineOrderRef(order) {
        const preset = order.preset_id;
        const ref = await makeAwaitable(this.dialog, TextInputPopup, {
            title: _t("%s order number", preset.name),
            placeholder: _t("Order number on the %s tablet", preset.name),
            startingValue: order.online_order_ref || "",
        });
        const value = (ref || "").trim();
        if (!value) {
            return false;
        }
        order.online_order_ref = value;
        order.floating_order_name = `${preset.name} ${value}`;
        return true;
    },

    /**
     * Payment on a counter order (Takeaway, Swiggy, Zomato): the dishes go to
     * the kitchen without asking. Table orders keep Odoo's question.
     */
    async _askForPreparation() {
        const order = this.getOrder();
        const preset = order?.preset_id;
        const counter = preset?.kitchen_status_board || preset?.kitchen_online;
        if (!this.config.is_kitchen_pos || !counter || order.table_id || order.isRefund) {
            return await super._askForPreparation(...arguments);
        }
        if (!order.hasChange) {
            return;
        }
        try {
            this.env.services.ui.block();
            await this.sendOrderInPreparationUpdateLastChange(order);
        } finally {
            this.env.services.ui.unblock();
        }
    },

    async addLineToOrder(vals, order, opts = {}, configure = true) {
        const result = await super.addLineToOrder(...arguments);
        order?.kitchenSyncParcel?.();
        return result;
    },

    async pay() {
        const order = this.getOrder();
        if (order?.preset_id?.kitchen_online && !order.online_order_ref) {
            if (!(await this.askOnlineOrderRef(order))) {
                this.notification.add(
                    _t("Enter the %s order number before payment.", order.preset_id.name),
                    { type: "warning" }
                );
                return;
            }
        }
        order?.kitchenSyncParcel?.();
        return await super.pay(...arguments);
    },
});

patch(PaymentScreen.prototype, {
    setup() {
        super.setup(...arguments);
        if (!this.pos.config.use_presets) {
            return;
        }
        // Swiggy / Zomato orders are paid only with their own method, and
        // those methods are not offered for the other order types.
        const preset = this.pos.getOrder()?.preset_id;
        const own = new Set((preset?.kitchen_payment_method_ids || []).map((m) => m.id));
        const reserved = new Set(
            this.pos.models["pos.preset"]
                .getAll()
                .flatMap((p) => (p.kitchen_payment_method_ids || []).map((m) => m.id))
        );
        const methods = this.payment_methods_from_config.filter((m) =>
            own.size ? own.has(m.id) : !reserved.has(m.id)
        );
        if (methods.length) {
            this.payment_methods_from_config = methods;
        }
    },

    async validateOrder(isForceValidate) {
        const allowed = new Set(this.payment_methods_from_config.map((m) => m.id));
        const wrong = this.currentOrder.payment_ids.filter(
            (p) => !allowed.has(p.payment_method_id?.id)
        );
        if (wrong.length) {
            this.notification.add(
                _t(
                    "%(method)s cannot be used for a %(type)s order. Remove that payment line.",
                    {
                        method: wrong[0].payment_method_id?.name || "",
                        type: this.currentOrder.preset_id?.name || "",
                    }
                ),
                { type: "danger" }
            );
            return;
        }
        return await super.validateOrder(...arguments);
    },
});

patch(OrderPaymentValidation.prototype, {
    async afterOrderValidation() {
        // A counter order (Takeaway, Swiggy, Zomato) paid without pressing
        // Order still reaches the kitchen.
        const config = this.pos.config;
        if (config.module_pos_restaurant && config.is_kitchen_pos && !this.order.table_id) {
            try {
                await this.pos.checkPreparationStateAndSentOrderInPreparation(this.order, {
                    orderDone: true,
                });
            } catch (error) {
                console.warn("Kitchen display: paid counter order not sent", error);
            }
        }
        return await super.afterOrderValidation(...arguments);
    },
});
