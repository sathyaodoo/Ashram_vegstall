import { registry } from "@web/core/registry";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as FloorScreen from "@pos_restaurant/../tests/tours/utils/floor_screen_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as RestaurantProductScreen from "@pos_restaurant/../tests/tours/utils/product_screen_util";
import * as SplitBillScreen from "@pos_restaurant/../tests/tours/utils/split_bill_screen_util";
import * as TicketScreen from "@point_of_sale/../tests/pos/tours/utils/ticket_screen_util";

// The waiter sends a table's dishes to the kitchen.
registry.category("web_tour.tours").add("santhigiri_kitchen_send", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            FloorScreen.clickTable("5"),
            ProductScreen.clickDisplayedProduct("Kitchen Dosa"),
            ProductScreen.clickDisplayedProduct("Kitchen Dosa"),
            ProductScreen.clickDisplayedProduct("Kitchen Meals"),
            RestaurantProductScreen.clickOrderButton(),
            FloorScreen.isShown(),
            FloorScreen.clickTable("5"),
            RestaurantProductScreen.orderlinesHaveNoChange(),
        ].flat(),
});

// The cook takes the ticket through Preparing to Ready.
registry.category("web_tour.tours").add("santhigiri_kitchen_display", {
    steps: () => [
        {
            content: "the ticket for table 5 is on the Kitchen display",
            trigger: '.o_kds_ticket.o_kds_state_new:contains("5"):contains("Kitchen Dosa")',
        },
        {
            content: "the batch dish is marked to serve",
            trigger: '.o_kds_ticket .o_kds_line:contains("Kitchen Meals") .o_kds_serve',
        },
        {
            content: "start preparing",
            trigger: ".o_kds_ticket .o_kds_start",
            run: "click",
        },
        {
            content: "mark ready",
            trigger: ".o_kds_ticket.o_kds_state_preparing .o_kds_ready",
            run: "click",
        },
        {
            content: "the board is empty again",
            trigger: ".o_kds_empty",
        },
        {
            content: "open the Done list",
            trigger: ".o_kds_toggle_done",
            run: "click",
        },
        {
            content: "the ticket is in the Done list",
            trigger: '.o_kds_ticket.o_kds_state_ready:contains("Kitchen Dosa") .o_kds_recall',
        },
    ],
});

// Table 5 splits the bill after the dishes went to the kitchen: the moved
// dishes stay sent, only what is added later goes to the kitchen.
registry.category("web_tour.tours").add("santhigiri_kitchen_split", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            FloorScreen.clickTable("5"),
            ProductScreen.clickDisplayedProduct("Kitchen Dosa"),
            ProductScreen.clickDisplayedProduct("Kitchen Dosa"),
            ProductScreen.clickDisplayedProduct("Kitchen Dosa"),
            ProductScreen.clickDisplayedProduct("Kitchen Meals"),
            RestaurantProductScreen.clickOrderButton(),
            FloorScreen.isShown(),
            FloorScreen.clickTable("5"),
            RestaurantProductScreen.orderlinesHaveNoChange(),

            // One dosa and the meals on a separate bill.
            ProductScreen.clickControlButton("Split"),
            SplitBillScreen.clickOrderline("Kitchen Dosa"),
            SplitBillScreen.clickOrderline("Kitchen Meals"),
            SplitBillScreen.clickButton("Split"),
            RestaurantProductScreen.orderlinesHaveNoChange(),

            // That person orders one more dosa.
            ProductScreen.clickDisplayedProduct("Kitchen Dosa"),
            RestaurantProductScreen.clickOrderButton(),
            Chrome.clickOrders(),
            TicketScreen.selectOrder("5B"),
            TicketScreen.loadSelectedOrder(),
            RestaurantProductScreen.orderlinesHaveNoChange(),
        ].flat(),
});
