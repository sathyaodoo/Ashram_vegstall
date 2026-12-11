import { registry } from "@web/core/registry";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as FloorScreen from "@pos_restaurant/../tests/tours/utils/floor_screen_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as ReceiptScreen from "@point_of_sale/../tests/pos/tours/utils/receipt_screen_util";
import * as PosLoyalty from "@pos_loyalty/../tests/tours/utils/pos_loyalty_util";
import * as Order from "@point_of_sale/../tests/generic_helpers/order_widget_util";
import { inLeftSide } from "@point_of_sale/../tests/pos/tours/utils/common";

function meals(times) {
    return Array.from({ length: times }, () => ProductScreen.clickDisplayedProduct("Kitchen Meals"));
}

function payCash(table = false) {
    return [
        ProductScreen.clickPayButton(false),
        // Table orders: Odoo asks to send unsent dishes to the kitchen.
        table ? Dialog.confirm("Order") : [],
        PaymentScreen.isShown(),
        PaymentScreen.clickPaymentMethod("Cash"),
        PaymentScreen.clickValidate(),
        ReceiptScreen.receiptIsThere(),
        ReceiptScreen.clickNextOrder(),
    ];
}

registry.category("web_tour.tours").add("santhigiri_kitchen_points", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),

            // Table 5: Meera is found by her phone number, with her points.
            FloorScreen.clickTable("5"),
            { content: "Customer button", trigger: ".product-screen .set-partner", run: "click" },
            {
                content: "type Meera's phone",
                trigger: ".o_kitchen_customer_phone",
                run: "edit +91 98470 12345",
            },
            {
                content: "Meera found with 150 points",
                trigger: ".o_kitchen_customer_found:contains('Meera'):contains('150')",
            },
            Dialog.confirm("Apply"),
            PosLoyalty.customerIs("Meera"),

            // Rs 640: below Rs 699, no reward offered.
            meals(8),
            PosLoyalty.isRewardButtonHighlighted(false),
            // Rs 720: 100 points = Rs 100 off.
            meals(1),
            PosLoyalty.claimReward("100 off"),
            inLeftSide(PosLoyalty.hasRewardLine("100 off", "-100.00")),
            PosLoyalty.orderTotalIs("620.00"),
            // Only once per bill.
            PosLoyalty.isRewardButtonHighlighted(false),
            payCash(true),

            // Takeaway for a new customer: registered by phone and name.
            FloorScreen.clickNewOrder(),
            ProductScreen.selectPreset("Dine In", "Takeaway"),
            {
                content: "type a new phone number",
                trigger: ".o_kitchen_customer_phone",
                run: "edit 9000000001",
            },
            { content: "new customer", trigger: ".o_kitchen_customer_new" },
            { content: "type the name", trigger: ".o_kitchen_customer_name", run: "edit Anu" },
            Dialog.confirm("Apply"),
            PosLoyalty.customerIs("Anu"),
            meals(2),
            inLeftSide(Order.hasLine({ productName: "Kitchen Meals", quantity: "2" })),
            payCash(),

            // Swiggy: no points for the platform, no reward offered.
            FloorScreen.clickNewOrder(),
            ProductScreen.selectPreset("Dine In", "Swiggy"),
            { content: "Swiggy order no.", trigger: ".modal .modal-body :is(input, textarea)", run: "edit SW55" },
            Dialog.confirm(),
            meals(9),
            PosLoyalty.isRewardButtonHighlighted(false),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickValidate(),
            ReceiptScreen.receiptIsThere(),
            ReceiptScreen.clickNextOrder(),
        ].flat(Infinity),
});
