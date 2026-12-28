import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { ask, makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

/**
 * Loyalty points used on a bill: before it is validated, an OTP is sent by
 * SMS to the customer and the cashier types it in. The server refuses the
 * points without it, so this only makes the step smooth.
 */
patch(OrderPaymentValidation.prototype, {
    async validateOrder(isForceValidate) {
        for (const card of this.santhigiriOtpCards()) {
            if (!(await this.santhigiriAskOtp(card))) {
                return false;
            }
        }
        return super.validateOrder(...arguments);
    },

    /** Cards whose points this bill uses and that still need their OTP. */
    santhigiriOtpCards() {
        const order = this.order;
        const done = order.uiState.santhigiriOtpOk || {};
        const cards = new Map();
        for (const line of order._get_reward_lines()) {
            const card = line.coupon_id;
            const program = card?.program_id;
            if (!card || card.id < 1 || !(line.points_cost > 0) || done[card.id]) {
                continue;
            }
            if (program?.program_type === "loyalty" && program.pos_redeem_otp) {
                cards.set(card.id, card);
            }
        }
        return [...cards.values()];
    },

    santhigiriError(error) {
        return error?.data?.message || error?.message || _t("Something went wrong.");
    },

    async santhigiriSendOtp(card) {
        try {
            return await this.pos.data.call("santhigiri.loyalty.otp", "pos_send_otp", [card.id]);
        } catch (error) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("OTP not sent"),
                body: this.santhigiriError(error),
            });
            return false;
        }
    },

    /** Send the OTP, ask for it, check it. True once verified. */
    async santhigiriAskOtp(card) {
        let sent = await this.santhigiriSendOtp(card);
        if (!sent) {
            return false;
        }
        const customer = card.partner_id?.name || this.order.getPartner()?.name || "";
        while (true) {
            let subtitle = _t("Ask %(customer)s for the code sent by SMS to %(phone)s.", {
                customer,
                phone: sent.phone,
            });
            if (sent.test_code) {
                subtitle += " " + _t("(Test mode, code: %s)", sent.test_code);
            }
            const code = await makeAwaitable(this.pos.dialog, NumberPopup, {
                title: _t("OTP to redeem points"),
                subtitle,
                placeholder: "______",
                startingValue: "",
                confirmButtonLabel: _t("Verify"),
                isValid: (value) => /^\d{6}$/.test(String(value || "")),
            });
            if (code === undefined || code === null || code === false) {
                return false;
            }
            let result;
            try {
                result = await this.pos.data.call("santhigiri.loyalty.otp", "pos_verify_otp", [
                    card.id,
                    String(code),
                ]);
            } catch (error) {
                result = { ok: false, message: this.santhigiriError(error) };
            }
            if (result.ok) {
                this.order.uiState.santhigiriOtpOk = {
                    ...(this.order.uiState.santhigiriOtpOk || {}),
                    [card.id]: true,
                };
                return true;
            }
            const needsNew = Boolean(result.new_code);
            const again = await ask(this.pos.dialog, {
                title: _t("OTP not accepted"),
                body: result.message,
                confirmLabel: needsNew ? _t("Send new OTP") : _t("Try again"),
                cancelLabel: _t("Cancel"),
            });
            if (!again) {
                return false;
            }
            if (needsNew) {
                sent = await this.santhigiriSendOtp(card);
                if (!sent) {
                    return false;
                }
            }
        }
    },
});
