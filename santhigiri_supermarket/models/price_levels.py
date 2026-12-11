# -*- coding: utf-8 -*-
"""Today's Rates as the old Price List (Advanced): cost and margins drive the rates.

Latest Cost and the three Margin % are entered; Retail (the selling rate),
Wholesale and Shop follow: cost x (1 + margin %) + GST, to the rupee, never
above the MRP. A purchase receipt updates the cost, so the rates follow the
market. The first cost on an item keeps its rates and works out the margins
from them. A rate set directly (item form, import) recalculates its margin.
"""
from odoo import api, fields, models
from odoo.tools import float_round

#: The old software's price levels besides Retail (the selling rate):
#: kept as fixed prices in two Odoo price lists of these names, so sales
#: orders, customers or a counter can use them.
PRICE_LEVELS = {'wholesale': 'Wholesale', 'shop': 'Shop'}
#: Each level: (rate field, margin field).
LEVEL_FIELDS = {
    'retail': ('list_price', 'supermarket_margin'),
    'wholesale': ('supermarket_wholesale_price', 'supermarket_wholesale_margin'),
    'shop': ('supermarket_shop_price', 'supermarket_shop_margin'),
}
#: Rates are rounded to the rupee.
RATE_ROUNDING = 1.0
#: Context key: rates and margins being set from each other (no recursion).
PRICING_CTX = 'supermarket_pricing'


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    supermarket_last_cost = fields.Float(
        string='Latest Cost', digits='Product Price', copy=False,
        help='Cost per unit without GST (per kg for weighed items): set by every purchase '
             'receipt, or typed on Today\'s Rates. Retail, Wholesale and Shop rates follow it '
             'by their margins.')
    supermarket_gst = fields.Float(string='GST %', compute='_compute_supermarket_gst', digits=(16, 2))
    supermarket_margin = fields.Float(
        string='Margin %', digits=(16, 2), copy=False,
        help='Margin on the latest cost, on the rate without GST. Sets the Retail rate.')
    supermarket_wholesale_price = fields.Float(
        string='Wholesale', digits='Product Price',
        compute='_compute_supermarket_levels', inverse='_inverse_supermarket_wholesale',
        help='Rate with GST in the "Wholesale" price list.')
    supermarket_wholesale_margin = fields.Float(
        string='W. Margin %', digits=(16, 2), copy=False,
        help='Margin on the latest cost. Sets the Wholesale rate.')
    supermarket_shop_price = fields.Float(
        string='Shop', digits='Product Price',
        compute='_compute_supermarket_levels', inverse='_inverse_supermarket_shop',
        help='Rate with GST in the "Shop" price list.')
    supermarket_shop_margin = fields.Float(
        string='S. Margin %', digits=(16, 2), copy=False,
        help='Margin on the latest cost. Sets the Shop rate.')

    # -- Price levels as price lists ----------------------------------------
    @api.model
    def _supermarket_level_pricelist(self, level, create=False):
        company = self.env.company
        Pricelist = self.env['product.pricelist'].sudo()
        pricelist = Pricelist.search([('name', '=', PRICE_LEVELS[level]),
                                      ('company_id', 'in', [company.id, False])], limit=1)
        if not pricelist and create:
            pricelist = Pricelist.create({'name': PRICE_LEVELS[level], 'company_id': company.id,
                                          'currency_id': company.currency_id.id})
        return pricelist

    def _supermarket_level_items(self, pricelist):
        if not pricelist:
            return self.env['product.pricelist.item']
        return self.env['product.pricelist.item'].sudo().search([
            ('pricelist_id', '=', pricelist.id), ('applied_on', '=', '1_product'),
            ('product_tmpl_id', 'in', self.ids), ('compute_price', '=', 'fixed'),
            ('min_quantity', '<=', 1), ('date_start', '=', False), ('date_end', '=', False),
        ])

    def _compute_supermarket_levels(self):
        for level in PRICE_LEVELS:
            items = self._supermarket_level_items(self._supermarket_level_pricelist(level))
            price = {item.product_tmpl_id.id: item.fixed_price for item in items}
            for template in self:
                template['supermarket_%s_price' % level] = price.get(template.id, 0.0)

    def _supermarket_set_level(self, level):
        pricelist = self._supermarket_level_pricelist(level, create=True)
        items = self._supermarket_level_items(pricelist)
        for template in self:
            price = template['supermarket_%s_price' % level]
            item = items.filtered(lambda i: i.product_tmpl_id == template)[:1]
            if not price:
                item.unlink()
            elif item:
                item.fixed_price = price
            else:
                items.create({'pricelist_id': pricelist.id, 'applied_on': '1_product',
                              'product_tmpl_id': template.id, 'compute_price': 'fixed',
                              'fixed_price': price})

    def _inverse_supermarket_wholesale(self):
        self._supermarket_set_level('wholesale')

    def _inverse_supermarket_shop(self):
        self._supermarket_set_level('shop')

    # -- GST, margins and rates ---------------------------------------------
    @api.depends('taxes_id')
    def _compute_supermarket_gst(self):
        for template in self:
            template.supermarket_gst = sum(template._supermarket_taxes().mapped('amount'))

    def _supermarket_taxes(self):
        self.ensure_one()
        return self.taxes_id._filter_taxes_by_company(self.company_id or self.env.company)

    def _supermarket_margin_of(self, price):
        """Margin % of a rate with GST on the latest cost (the cost has no GST)."""
        self.ensure_one()
        cost, taxes = self.supermarket_last_cost, self._supermarket_taxes()
        if not cost or not price:
            return 0.0
        net = taxes.compute_all(price, currency=self.currency_id)['total_excluded'] if taxes else price
        return round((net - cost) / cost * 100, 2)

    def _supermarket_rate_for(self, margin):
        """Cost + margin + GST, to the rupee, never above the MRP."""
        self.ensure_one()
        taxes = self._supermarket_taxes()
        net = self.supermarket_last_cost * (1 + margin / 100)
        rate = net
        if taxes and all(taxes.mapped('price_include')):
            rate = taxes.compute_all(net, currency=self.currency_id, handle_price_include=False)['total_included']
        rate = max(float_round(rate, precision_rounding=RATE_ROUNDING), 0.0)
        if self.supermarket_mrp and rate > self.supermarket_mrp:
            rate = self.supermarket_mrp
        return rate

    def _supermarket_reprice(self, levels, typed=()):
        """New rates from the cost and margins of these levels. A level
        without a margin yet (``typed`` excepted) keeps its rate and gets its
        margin from it: the first cost on an item changes no rate."""
        for template in self.filtered('supermarket_last_cost'):
            vals = {}
            for level in levels:
                price_field, margin_field = LEVEL_FIELDS[level]
                margin, price = template[margin_field], template[price_field]
                if not margin and level not in typed:
                    if price:
                        vals[margin_field] = template._supermarket_margin_of(price)
                    continue
                rate = template._supermarket_rate_for(margin)
                if template.currency_id.compare_amounts(rate, price):
                    vals[price_field] = rate
                if template.supermarket_mrp and rate == template.supermarket_mrp:
                    vals[margin_field] = template._supermarket_margin_of(rate)  # capped at the MRP
            if vals:
                template.with_context(**{PRICING_CTX: True}).write(vals)

    def _supermarket_margins_from_rates(self, levels):
        """Rate set directly (or GST changed): its margin follows."""
        for template in self.filtered('supermarket_last_cost'):
            vals = {}
            for level in levels:
                price_field, margin_field = LEVEL_FIELDS[level]
                margin = template._supermarket_margin_of(template[price_field])
                if round(template[margin_field], 2) != margin:
                    vals[margin_field] = margin
            if vals:
                template.with_context(**{PRICING_CTX: True}).write(vals)

    def write(self, vals):
        result = super().write(vals)
        if self.env.context.get(PRICING_CTX):
            return result
        typed = {level for level, (_price, margin) in LEVEL_FIELDS.items() if margin in vals}
        reprice = set(LEVEL_FIELDS) if 'supermarket_last_cost' in vals else set(typed)
        if reprice:
            self._supermarket_reprice(reprice, typed)
        follow = {level for level, (price, _margin) in LEVEL_FIELDS.items()
                  if price in vals or 'taxes_id' in vals} - reprice
        if follow:
            self._supermarket_margins_from_rates(follow)
        return result

    @api.model
    def _supermarket_counter_domain(self):
        """Items on Today's Rates: sold at the Supermarket counter."""
        root = self.env['pos.category'].sudo().search([('name', '=', 'Supermarket'), ('parent_id', '=', False)],
                                                      limit=1)
        return [('pos_categ_ids', 'child_of', root.id)] if root else [('id', '=', 0)]

    @api.model
    def _supermarket_set_received_cost(self, moves):
        """Purchase receipt: the item's latest cost (its rates follow).
        Supermarket items only: Restaurant / Food Court rates are not touched."""
        counter = self.sudo().search(self._supermarket_counter_domain() + [
            ('product_variant_ids', 'in', moves.product_id.ids)])
        for move in moves.filtered(lambda m: m.purchase_line_id and m.product_id.product_tmpl_id in counter):
            rate = move.purchase_line_id.with_context(conversion_date=move.date)._get_stock_move_price_unit()
            if rate > 0:
                move.product_id.product_tmpl_id.sudo().with_company(move.company_id).write(
                    {'supermarket_last_cost': rate})

    @api.model
    def _supermarket_init_costs(self):
        """Upgrade from the computed Latest Cost: keep it (latest batch, last
        purchase, item cost) and work out the margins from today's rates."""
        Lot = self.env['stock.lot'].sudo()
        for template in self.with_context(active_test=False).search(self._supermarket_counter_domain()):
            template = template.with_company(template.company_id or self.env.company)
            lot = Lot.search([('product_id', 'in', template.product_variant_ids.ids),
                              ('supermarket_purchase_date', '!=', False)],
                             order='supermarket_purchase_date desc, id desc', limit=1)
            cost = lot.supermarket_purchase_rate \
                or ('last_purchase_price' in template._fields and template.last_purchase_price) \
                or template.standard_price
            if cost > 0 and not template.supermarket_last_cost:
                template.write({'supermarket_last_cost': cost})
