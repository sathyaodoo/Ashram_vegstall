import { Component, onWillUnmount, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { rpc } from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { SelfOrder, useSelfOrder } from "@pos_self_order/app/services/self_order_service";
import { ConfirmationPage } from "@pos_self_order/app/pages/confirmation_page/confirmation_page";
import { OrdersHistoryPage } from "@pos_self_order/app/pages/order_history_page/order_history_page";
import { CancelPopup } from "@pos_self_order/app/components/cancel_popup/cancel_popup";

const { DateTime } = luxon;

/** Seconds left to cancel the last QR order (0 when none). */
function cancelSecondsLeft(order) {
    let deadline = order?.self_cancel_deadline;
    if (!deadline || order.state !== "draft") {
        return 0;
    }
    if (typeof deadline === "string") {
        deadline = DateTime.fromSQL(deadline, { zone: "utc" });
    }
    return Math.max(0, Math.floor(deadline.diffNow("seconds").seconds));
}

patch(SelfOrder.prototype, {
    /** Cancel what was just ordered from this phone (server checks the time). */
    async kitchenCancelLastOrder(order) {
        try {
            const data = await rpc("/santhigiri_kitchen/self_order/cancel_last", {
                access_token: this.access_token,
                order_id: order.id,
                order_access_token: order.access_token,
            });
            this.models.connectNewData(data);
            const updated = this.models["pos.order"].getBy("uuid", order.uuid);
            updated.self_cancel_deadline = false;
            this.data.debouncedSynchronizeLocalDataInIndexedDB();
            this.notification.add(_t("Your order was cancelled."), { type: "success" });
            if (!updated || updated.state === "cancel") {
                this.selectedOrderUuid = null;
                this.router.navigate("default");
            }
        } catch (error) {
            this.handleErrorNotification(error, [order.access_token]);
        }
    },
});

/** "Cancel order (1:45)": shown for 2 minutes after a QR order, then gone. */
export class KitchenQrCancelButton extends Component {
    static template = "santhigiri_kitchen.QrCancelButton";
    static props = { order: Object };

    setup() {
        this.selfOrder = useSelfOrder();
        this.dialog = useService("dialog");
        this.state = useState({ left: cancelSecondsLeft(this.props.order), busy: false });
        this.timer = setInterval(() => {
            this.state.left = cancelSecondsLeft(this.props.order);
        }, 1000);
        onWillUnmount(() => clearInterval(this.timer));
    }

    get label() {
        const minutes = Math.floor(this.state.left / 60);
        const seconds = String(this.state.left % 60).padStart(2, "0");
        return `${minutes}:${seconds}`;
    }

    onClick() {
        this.dialog.add(CancelPopup, {
            title: _t("Cancel order"),
            confirm: async () => {
                this.state.busy = true;
                try {
                    await this.selfOrder.kitchenCancelLastOrder(this.props.order);
                } finally {
                    this.state.busy = false;
                    this.state.left = cancelSecondsLeft(this.props.order);
                }
            },
        });
    }
}

ConfirmationPage.components = { ...ConfirmationPage.components, KitchenQrCancelButton };
OrdersHistoryPage.components = { ...OrdersHistoryPage.components, KitchenQrCancelButton };
