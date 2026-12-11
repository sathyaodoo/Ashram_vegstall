# -*- coding: utf-8 -*-
import re

from odoo import api, fields, models
from odoo.fields import Command, Domain


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    stores_pack_size = fields.Char(
        string='Pack Size',
        help='Free text describing the purchase pack, e.g. "1 Bag = 25 Kgs".',
    )
    stores_on_hand_qty = fields.Float(
        string='Main Store Qty',
        digits='Product Unit',
        compute='_compute_stores_on_hand_qty',
        help='Quantity currently on hand in the Main Store.',
    )

    def _compute_stores_on_hand_qty(self):
        store = self.env['stock.location']._get_main_store(
            raise_if_not_found=False,
        )
        for template in self:
            template.stores_on_hand_qty = (
                template.with_context(location=store.id).qty_available
                if store else 0.0
            )

    def action_open_stock_ageing(self):
        """Stock Ageing of these items across every Stores location."""
        ageing = self.env['stores.stock.ageing'].create({
            'product_ids': [Command.set(self.product_variant_ids.ids)],
        })
        return ageing.action_view()


class ProductProduct(models.Model):
    _inherit = 'product.product'

    @api.model
    def name_search(self, name='', domain=None, operator='ilike', limit=100):
        """Put the closest name match on top while typing in a line.

        Core returns matches in plain alphabetical order, so typing "Sugar"
        can list "Powdered sugar" before "Sugar". Here a wider set of
        matches is fetched and ranked: exact name or code, then names
        starting with the text, then names with a word starting with it,
        then anything containing it.
        """
        if (not name or operator not in ('ilike', 'like', '=ilike', '=like')
                or operator in Domain.NEGATIVE_OPERATORS):
            return super().name_search(name, domain, operator, limit)
        pool = max((limit or 100) * 10, 300)
        results = super().name_search(name, domain, operator, pool)
        if len(results) <= 1:
            return results

        text = re.sub(r'\s+', ' ', name).strip().lower()
        word_start = re.compile(r'(^|[^0-9a-z])' + re.escape(text))
        products = {p.id: p for p in self.browse([r[0] for r in results])}

        def rank(result):
            product = products[result[0]]
            label = re.sub(r'\s+', ' ', product.name or '').strip().lower()
            code = (product.default_code or '').strip().lower()
            if label == text or code == text:
                level = 0
            elif label.startswith(text) or code.startswith(text):
                level = 1
            elif word_start.search(label):
                level = 2
            else:
                level = 3
            return (level, len(label), label)

        results = sorted(results, key=rank)
        return results[:limit] if limit else results
