import { registry } from "@web/core/registry";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as FloorScreen from "@pos_restaurant/../tests/tours/utils/floor_screen_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as Order from "@point_of_sale/../tests/generic_helpers/order_widget_util";
import { inLeftSide } from "@point_of_sale/../tests/pos/tours/utils/common";

function cardBadge(product, text) {
    return {
        content: `${product} card shows "${text}"`,
        trigger: `.product:has(.product-name:contains("${product}")) .o_kitchen_left:contains("${text}")`,
    };
}

registry.category("web_tour.tours").add("santhigiri_kitchen_sold_out", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            FloorScreen.clickTable("5"),

            // 2 plates in Ready Food; nothing cooked for the dosa.
            cardBadge("Kitchen Meals", "2 left"),
            cardBadge("Kitchen Dosa", "Sold out"),

            ProductScreen.clickDisplayedProduct("Kitchen Meals"),
            cardBadge("Kitchen Meals", "1 left"),
            ProductScreen.clickDisplayedProduct("Kitchen Meals"),
            cardBadge("Kitchen Meals", "Sold out"),

            // A third plate is refused.
            {
                content: "click the sold out meals",
                trigger: '.product:has(.product-name:contains("Kitchen Meals"))',
                run: "click",
            },
            Dialog.is({ title: "Sold out" }),
            Dialog.confirm(),
            inLeftSide(Order.hasLine({ productName: "Kitchen Meals", quantity: "2" })),
        ].flat(),
});
