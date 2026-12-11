import { registry } from "@web/core/registry";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as ReceiptScreen from "@point_of_sale/../tests/pos/tours/utils/receipt_screen_util";
import { scan_barcode } from "@point_of_sale/../tests/generic_helpers/utils";
import * as PosHr from "@pos_hr/../tests/tours/utils/pos_hr_helpers";

// The cashier logs in with a PIN, scans a scale label and a packed item -
// without being able to change a price - and takes cash.
registry.category("web_tour.tours").add("santhigiri_supermarket_counter", {
    steps: () =>
        [
            Chrome.startPoS(),
            PosHr.login("Cashier Tom", "5555"),
            Dialog.confirm("Open Register"),
            // Yes Weigh scale labels: item code # weight in grams.
            scan_barcode("0000008#01250"),
            ProductScreen.selectedOrderlineHas("Carrot", "1.25"),
            // The real label printed at the stall: TOMATO 2.170 kg at Rs 42.
            scan_barcode("0000084#02170"),
            ProductScreen.selectedOrderlineHas("TOMATO", "2.17", "91.14"),
            // A packed item whose barcode starts with 10 (read as a batch by Odoo's rules).
            scan_barcode("1086040"),
            ProductScreen.selectedOrderlineHas("Lemon Pickle", "1", "40.00"),
            scan_barcode("2000000000015"),
            ProductScreen.selectedOrderlineHas("Ghee", "1"),
            {
                content: "a cashier cannot change the price",
                trigger: ".numpad button.numpad-price[disabled]",
            },
            ProductScreen.totalAmountIs("626.14"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            ReceiptScreen.isShown(),
        ].flat(),
});
