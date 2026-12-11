/** @odoo-module */
// Odoo's default barcode rules read every code starting with 10 as a batch
// (lot) number, and the counter has nothing to do with a batch scanned on
// its own. Items whose own barcode starts with 10 (e.g. Santhigiri pickles
// 1086023) would then never scan: treat such a code as the item it is.
import { patch } from "@web/core/utils/patch";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { useBarcodeReader } from "@point_of_sale/app/hooks/barcode_reader_hook";

patch(ProductScreen.prototype, {
    setup() {
        super.setup(...arguments);
        useBarcodeReader({ lot: this._santhigiriScanLotAsProduct });
    },
    async _santhigiriScanLotAsProduct(code) {
        return this._barcodeProductAction({ ...code, type: "product", base_code: code.code });
    },
});
