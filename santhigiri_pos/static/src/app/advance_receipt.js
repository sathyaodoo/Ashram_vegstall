import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { OrderReceipt } from "@point_of_sale/app/screens/receipt_screen/receipt/order_receipt";
import { TicketScreen } from "@point_of_sale/app/screens/ticket_screen/ticket_screen";
import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { OrderDisplay } from "@point_of_sale/app/components/order_display/order_display";
import { formatCurrency } from "@web/core/currency";

/** What an advance bill is, read from its ``advance_data`` (null otherwise). */
export function advanceInfo(order) {
    if (!order?.advance_data) {
        return null;
    }
    let data;
    try {
        data = JSON.parse(order.advance_data);
    } catch {
        return null;
    }
    if (!["book", "settle", "cancel"].includes(data?.action)) {
        return null;
    }
    const product = order.config?.advance_product_id;
    const advanceLines = order.lines.filter((line) => product && line.product_id?.id === product.id);
    const linesAmount = advanceLines.reduce((sum, line) => sum + line.priceIncl, 0);
    const receipt = data.receipt || {};
    return {
        kind: data.action,
        ref: order.advance_ref || receipt.ref || "",
        bookingRef: receipt.booking_ref || "",
        // Booking: +advance on the bill; delivery / refund: -advance.
        amount: Math.abs(linesAmount),
        items: receipt.items || [],
        total: receipt.total,
        balance: receipt.balance,
        delivery: receipt.delivery || "",
        note: data.note || "",
    };
}

/**
 * Booking prints an ADVANCE RECEIPT (items booked, advance, balance; not a
 * tax invoice). Delivery prints the one bill: items at full total, then
 * "Less: Advance paid" and the balance.
 */
patch(OrderReceipt.prototype, {
    get advance() {
        return advanceInfo(this.order);
    },
    get advanceIsBooking() {
        return this.advance?.kind === "book";
    },
    /** Booking receipt with its items known (older bookings print as before). */
    get advanceBookingItems() {
        const advance = this.advance;
        return advance?.kind === "book" && advance.items.length ? advance.items : null;
    },
    get advanceDelivery() {
        const advance = this.advance;
        return advance?.kind === "settle" ? advance : null;
    },
    /** Added back to the subtotal / total of a delivery bill. */
    get advanceDeducted() {
        return this.advanceDelivery?.amount || 0;
    },
    isAdvanceLine(line) {
        const product = this.order.config?.advance_product_id;
        return Boolean(product && line.product_id?.id === product.id);
    },
    hideAdvanceLine(line) {
        return Boolean(this.advanceDelivery && this.isAdvanceLine(line));
    },
});

/**
 * A delivery bill holds the items at full price and -advance, so Odoo's
 * total is the balance. On screen show the full amount, then the advance
 * and the balance, as the printed bill does.
 */
function advanceDeliveryFigures(order) {
    const info = advanceInfo(order);
    if (info?.kind !== "settle") {
        return null;
    }
    const currency = order.currency;
    const fmt = (amount) => formatCurrency(amount, currency.id);
    return {
        ref: info.ref,
        total: fmt(order.priceIncl + info.amount),
        totalExcl: fmt(order.priceExcl + info.amount),
        advance: fmt(-info.amount),
        balance: fmt(order.priceIncl),
    };
}

patch(OrderDisplay.prototype, {
    get advanceDelivery() {
        return advanceDeliveryFigures(this.order);
    },
});

patch(TicketScreen.prototype, {
    getTotal(order) {
        const figures = advanceDeliveryFigures(order);
        return figures ? figures.total : super.getTotal(...arguments);
    },
    advanceDeliveryNote(order) {
        const figures = advanceDeliveryFigures(order);
        return figures
            ? _t("%(advance)s advance · %(balance)s paid", figures)
            : "";
    },

    advanceTag(order) {
        const kind = advanceInfo(order)?.kind;
        return {
            book: _t("Advance"),
            settle: _t("Advance delivery"),
            cancel: _t("Advance refund"),
        }[kind] || "";
    },
});

function isAdvanceProductLine(line) {
    const product = line?.order_id?.config?.advance_product_id;
    return Boolean(product && line.product_id?.id === product.id);
}

patch(PosOrder.prototype, {
    /**
     * India: the advance receipt and the advance refund are not tax invoices,
     * so their header says "Ticket", not "Tax Invoice / INVOICE".
     */
    get isInCompany() {
        if (["book", "cancel"].includes(advanceInfo(this)?.kind)) {
            return false;
        }
        return super.isInCompany;
    },
    /**
     * Points: the advance is not a purchase. The booking and the refund earn
     * nothing; the delivery bill earns on its items at full price.
     */
    isLineValidForLoyaltyPoints(line) {
        return !isAdvanceProductLine(line) && super.isLineValidForLoyaltyPoints(...arguments);
    },
});

patch(PosOrderline.prototype, {
    ignoreLoyaltyPoints() {
        return isAdvanceProductLine(this) || super.ignoreLoyaltyPoints(...arguments);
    },
});

/**
 * Booking: no receipt. After payment the POS shows the "Amount Paid" check
 * mark for a moment and goes on to a new order; nothing is printed. The
 * customer gets their one bill on delivery, with the advance taken off.
 */
patch(OrderPaymentValidation.prototype, {
    get advanceIsBooking() {
        return advanceInfo(this.order)?.kind === "book";
    },
    get nextPage() {
        if (this.advanceIsBooking) {
            return { page: "FeedbackScreen", params: { orderUuid: this.order.uuid } };
        }
        return super.nextPage;
    },
    get canPrintReceipt() {
        return !this.advanceIsBooking && super.canPrintReceipt;
    },
});
