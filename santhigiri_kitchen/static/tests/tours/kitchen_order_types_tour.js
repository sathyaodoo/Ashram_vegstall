import { registry } from "@web/core/registry";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as FloorScreen from "@pos_restaurant/../tests/tours/utils/floor_screen_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as ReceiptScreen from "@point_of_sale/../tests/pos/tours/utils/receipt_screen_util";
import * as Order from "@point_of_sale/../tests/generic_helpers/order_widget_util";
import { inLeftSide } from "@point_of_sale/../tests/pos/tours/utils/common";
import { negate } from "@point_of_sale/../tests/generic_helpers/utils";

function typeInPopup(text) {
    return [
        { content: `type "${text}"`, trigger: ".modal .modal-body :is(input, textarea)", run: `edit ${text}` },
        Dialog.confirm(),
    ];
}

function walkInName(name) {
    // Takeaway without a phone number: the name for the kitchen only.
    return [
        { content: `type "${name}"`, trigger: ".o_kitchen_customer_name", run: `edit ${name}` },
        Dialog.confirm("Apply"),
    ];
}

function paymentMethodShown(name) {
    return {
        content: `payment method ${name} offered`,
        trigger: `.paymentmethods .paymentmethod .payment-name:contains("${name}")`,
    };
}

function paymentMethodNotShown(name) {
    return {
        content: `payment method ${name} not offered`,
        trigger: negate(`.paymentmethods .paymentmethod .payment-name:contains("${name}")`),
    };
}

registry.category("web_tour.tours").add("santhigiri_kitchen_order_types", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),

            // Takeaway for Ravi: 2 meals at Rs 10 parcel charge each.
            FloorScreen.clickNewOrder(),
            ProductScreen.selectPreset("Dine In", "Takeaway"),
            walkInName("Ravi"),
            ProductScreen.clickDisplayedProduct("Kitchen Meals"),
            ProductScreen.clickDisplayedProduct("Kitchen Meals"),
            inLeftSide(Order.hasLine({ productName: "Parcel Charges", quantity: "1", price: "20.00" })),
            // A dosa has no parcel charge set.
            ProductScreen.clickDisplayedProduct("Kitchen Dosa"),
            inLeftSide(Order.hasLine({ productName: "Parcel Charges", price: "20.00" })),
            ProductScreen.clickPayButton(),
            paymentMethodShown("Cash"),
            paymentMethodNotShown("Swiggy"),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            ReceiptScreen.receiptIsThere(),
            { content: "receipt shows the order type", trigger: ".o_kitchen_receipt_type:contains('Takeaway')" },
            { content: "receipt shows the token", trigger: ".o_kitchen_receipt_type:contains('Token')" },
            ReceiptScreen.clickNextOrder(),

            // Takeaway, then changed to Swiggy: parcel charges go.
            FloorScreen.clickNewOrder(),
            ProductScreen.selectPreset("Dine In", "Takeaway"),
            walkInName("Anu"),
            ProductScreen.clickDisplayedProduct("Kitchen Meals"),
            inLeftSide(Order.hasLine({ productName: "Parcel Charges", price: "10.00" })),
            ProductScreen.selectPreset("Takeaway", "Swiggy"),
            Dialog.is({ title: "Swiggy order number" }),
            typeInPopup("SW778"),
            inLeftSide(Order.doesNotHaveLine({ productName: "Parcel Charges" })),
            ProductScreen.clickPayButton(),
            paymentMethodShown("Swiggy"),
            paymentMethodNotShown("Cash"),
            PaymentScreen.clickValidate(),
            ReceiptScreen.receiptIsThere(),
            { content: "receipt shows the Swiggy number", trigger: ".o_kitchen_receipt_type:contains('SW778')" },
            ReceiptScreen.clickNextOrder(),
        ].flat(),
});
