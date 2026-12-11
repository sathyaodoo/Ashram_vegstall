import { registry } from "@web/core/registry";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as FloorScreen from "@pos_restaurant/../tests/tours/utils/floor_screen_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as RestaurantProductScreen from "@pos_restaurant/../tests/tours/utils/product_screen_util";
import * as Numpad from "@point_of_sale/../tests/generic_helpers/numpad_util";
import { inLeftSide } from "@point_of_sale/../tests/pos/tours/utils/common";

// Dishes already sent to the kitchen are taken off the table: the waiter
// gives a reason before the cancellation reaches the kitchen (BRS 7.4).
registry.category("web_tour.tours").add("santhigiri_kitchen_void", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            FloorScreen.clickTable("5"),
            ProductScreen.clickDisplayedProduct("Kitchen Dosa"),
            ProductScreen.clickDisplayedProduct("Kitchen Dosa"),
            RestaurantProductScreen.clickOrderButton(),
            FloorScreen.isShown(),
            FloorScreen.clickTable("5"),
            // One dosa taken off and the change sent: reason first.
            inLeftSide([
                ...ProductScreen.clickLine("Kitchen Dosa", "2"),
                ...["⌫", "1"].map(Numpad.click),
                ...ProductScreen.selectedOrderlineHasDirect("Kitchen Dosa", "1"),
            ]),
            RestaurantProductScreen.clickOrderButton(),
            {
                content: "cancelling sent dishes needs a reason",
                trigger: ".modal .modal-title:contains(Reason for cancelling items already sent to the kitchen)",
            },
            { trigger: ".modal .control-reason-items li:contains(1 × Kitchen Dosa)" },
            {
                trigger: ".modal .control-reason-buttons button:contains(Customer changed / cancelled the order)",
                run: "click",
            },
            {
                trigger: ".modal .modal-footer .btn-primary:contains(Apply):not([disabled])",
                run: "click",
            },
            FloorScreen.isShown(),
            Chrome.waitRequest(),
            // The last dosa removed and the table released.
            FloorScreen.clickTable("5"),
            ProductScreen.isShown(),
            inLeftSide([
                {
                    content: "select the dosa line (it may already be selected)",
                    trigger: '.order-container .orderline:has(.product-name:contains("Kitchen Dosa"))',
                    async run(helpers) {
                        if (!this.anchor.classList.contains("selected")) {
                            await helpers.click();
                        }
                    },
                },
                {
                    trigger: '.order-container .orderline.selected:has(.product-name:contains("Kitchen Dosa"))',
                },
                ...["⌫", "⌫"].map(Numpad.click),
            ]),
            RestaurantProductScreen.releaseTable(),
            {
                content: "cancelling the table's order needs a reason",
                trigger: ".modal .modal-title:contains(Reason for cancelling this order)",
            },
            {
                trigger: ".modal .control-reason-buttons button:contains(Other)",
                run: "click",
            },
            {
                content: "'Other' needs a note",
                trigger: ".modal .modal-footer .btn-primary:contains(Apply)[disabled]",
            },
            { trigger: ".modal input.control-reason-note", run: "edit guest left" },
            {
                trigger: ".modal .modal-footer .btn-primary:contains(Apply):not([disabled])",
                run: "click",
            },
            FloorScreen.isShown(),
        ].flat(),
});
