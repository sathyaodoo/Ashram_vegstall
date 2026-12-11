import { registry } from "@web/core/registry";
import * as SelfUtils from "@pos_self_order/../tests/tours/utils/common";
import * as SelfProductPage from "@pos_self_order/../tests/tours/utils/product_page_util";
import * as SelfConfirmationPage from "@pos_self_order/../tests/tours/utils/confirmation_page_util";

// A customer orders from the table QR code.
registry.category("web_tour.tours").add("santhigiri_kitchen_qr_order", {
    steps: () => [
        SelfUtils.clickBtn("Order Now"),
        {
            content: "the dosa is sold out on the QR menu",
            trigger: '.o_self_product_box:has(span:contains("Kitchen Dosa")) .badge:contains("Sold out")',
        },
        SelfProductPage.clickProduct("Kitchen Meals"),
        SelfUtils.clickBtn("Checkout"),
        SelfUtils.clickBtn("Order"),
        SelfConfirmationPage.isShown(),
    ],
});
