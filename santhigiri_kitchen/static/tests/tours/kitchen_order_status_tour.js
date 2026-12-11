import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("santhigiri_kitchen_order_status", {
    steps: () => [
        {
            content: "Ravi's takeaway is still being prepared",
            trigger: ".o_order_status_preparing .o_order_status_token:contains('Ravi')",
        },
        {
            content: "the Swiggy order is ready to collect",
            trigger: ".o_order_status_ready .o_order_status_token:contains('SW778')",
        },
        {
            content: "hand it over",
            trigger: ".o_order_status_ready .o_order_status_token:contains('SW778') .o_order_status_pickup",
            run: "click",
        },
        {
            content: "the token is off the screen",
            trigger: ".o_order_status:not(:has(.o_order_status_token:contains('SW778')))",
        },
        {
            content: "undo is offered",
            trigger: ".o_order_status_undo",
        },
    ],
});
