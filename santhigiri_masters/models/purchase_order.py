# -*- coding: utf-8 -*-
from odoo import api, models


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    @api.constrains('partner_id', 'state')
    def _check_masters_vendor_status(self):
        """A blocked vendor cannot get a new RFQ or PO."""
        for order in self.filtered(lambda o: o.state in ('draft', 'sent', 'to approve')):
            order.partner_id._check_vendor_usable()

    def button_confirm(self):
        self.partner_id._check_vendor_usable()
        return super().button_confirm()

    def _add_supplier_to_product(self):
        """Keep the vendor's price on the item at the last price paid, so the
        next RFQ to the same vendor proposes it."""
        super()._add_supplier_to_product()
        partner = self.partner_id.commercial_partner_id
        for line in self.order_line.filtered(lambda l: l.product_id and not l.display_type):
            seller = line.product_id._select_seller(
                partner_id=partner, quantity=line.product_qty, date=self.date_order and self.date_order.date(),
                uom_id=line.product_uom_id, params={'order_id': self})
            if not seller or seller.currency_id != line.currency_id:
                continue
            price = line.product_uom_id._compute_price(line.price_unit, seller.product_uom_id) \
                if seller.product_uom_id and seller.product_uom_id != line.product_uom_id else line.price_unit
            if seller.currency_id.compare_amounts(seller.price, price):
                seller.sudo().price = price
