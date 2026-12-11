import { patch } from "@web/core/utils/patch";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { ProductCard } from "@point_of_sale/app/components/product_card/product_card";

patch(ProductCard.prototype, {
    setup() {
        super.setup(...arguments);
        this.pos = usePos();
    },

    /** Portions left, or null when the card is not a counted dish. */
    get kitchenLeft() {
        const product = this.props.product;
        // Combo popups pass variants; only menu cards (templates) are counted.
        if (!product?.product_variant_ids) {
            return null;
        }
        return this.pos.kitchenLeft(product);
    },
});
