import { registry } from "@web/core/registry";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as ReceiptScreen from "@point_of_sale/../tests/pos/tours/utils/receipt_screen_util";

// A 20% discount asks for its reason at Payment; the Bank (card / UPI)
// payment asks for its settlement reference before validating.
registry.category("web_tour.tours").add("santhigiri_pos_controls", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Desk Organizer", "1"),
            ProductScreen.clickNumpad("%", "2", "0"),
            ProductScreen.totalAmountIs("4.08"),
            ProductScreen.clickPayButton(false),
            {
                content: "the discount needs a reason",
                trigger: ".modal .modal-title:contains(Reason for the discounts)",
            },
            {
                content: "Apply is disabled until a reason is picked",
                trigger: ".modal .modal-footer .btn-primary:contains(Apply)[disabled]",
            },
            {
                trigger: ".modal .control-reason-buttons button:contains(Regular / bulk customer)",
                run: "click",
            },
            {
                trigger: ".modal .modal-footer .btn-primary:contains(Apply):not([disabled])",
                run: "click",
            },
            PaymentScreen.isShown(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            {
                content: "the bank payment asks for its reference",
                trigger: ".modal textarea",
                run: "edit UPI-778899",
            },
            {
                trigger: ".modal .modal-footer .btn-primary:contains(Apply)",
                run: "click",
            },
            ReceiptScreen.isShown(),
        ].flat(),
});
