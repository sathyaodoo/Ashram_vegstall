# -*- coding: utf-8 -*-
"""Profitability (BRS 10.5): what the Supermarket earns per category,
section and item - counter sales at cost, less what was written off and
what the stock counts found missing - so the bottom line is the net profit
of the goods, not only the gross margin at the till.
"""
from odoo import fields, models, tools

PROFIT_KINDS = [
    ('sale', 'Sales'),
    ('wastage', 'Wastage / Damage'),
    ('count', 'Stock Count'),
]


class SupermarketProfitability(models.Model):
    _name = 'supermarket.profitability'
    _description = 'Supermarket Profitability'
    _auto = False
    _order = 'date desc'
    # Flushed before reading, so a sale or count just made shows at once.
    _depends = {
        'pos.order': ['date_order', 'company_id', 'session_id', 'state'],
        'pos.order.line': ['order_id', 'product_id', 'qty', 'price_subtotal', 'total_cost', 'is_total_cost_computed'],
        'stock.move': ['date', 'company_id', 'product_id', 'product_qty', 'value', 'state', 'scrap_id',
                       'stores_count_id', 'location_id', 'location_dest_id'],
    }

    kind = fields.Selection(PROFIT_KINDS, string='Type', readonly=True)
    date = fields.Datetime(readonly=True)
    company_id = fields.Many2one('res.company', readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)
    product_id = fields.Many2one('product.product', string='Item', readonly=True)
    product_tmpl_id = fields.Many2one('product.template', string='Item Template', readonly=True)
    categ_id = fields.Many2one('product.category', string='Category', readonly=True)
    section_id = fields.Many2one('pos.category', string='Section', readonly=True)
    order_id = fields.Many2one('pos.order', string='Bill', readonly=True)
    quantity = fields.Float(digits='Product Unit', readonly=True,
                            help='Sold (refunds negative); written off or found short negative, found extra positive.')
    sales = fields.Monetary(string='Sales', readonly=True, help='Sales without tax, after discounts.')
    cost = fields.Monetary(string='Cost of Sales', readonly=True)
    gross_margin = fields.Monetary(string='Gross Margin', readonly=True, help='Sales - cost of sales.')
    wastage = fields.Monetary(string='Wastage', readonly=True, help='Cost of the stock scrapped.')
    count_variance = fields.Monetary(string='Count Variance', readonly=True,
                                     help='Stock counts: found extra (+) or short (-) at cost.')
    net_profit = fields.Monetary(string='Net Profit', readonly=True,
                                 help='Gross margin - wastage + count variance.')

    def _supermarket_shelf(self):
        """Moves from (or into) a Supermarket location or one below it."""
        return """
            EXISTS (SELECT 1 FROM stock_location smkt
                     WHERE smkt.is_supermarket AND %s.parent_path LIKE smkt.parent_path || '%%')
        """

    def _query(self):
        src = self._supermarket_shelf() % 'src'
        dest = self._supermarket_shelf() % 'dest'
        # While the counter session is open, Odoo has not costed AVCO / FIFO
        # lines yet: the item's current cost stands in until it closes.
        return f"""
            WITH first_section AS (
                SELECT rel.product_template_id, MIN(rel.pos_category_id) AS id
                  FROM pos_category_product_template_rel rel
              GROUP BY rel.product_template_id
            ),
            sale AS (
                SELECT l.id * 2 AS id, 'sale' AS kind, o.date_order AS date, o.company_id,
                       l.product_id, o.id AS order_id, l.qty AS quantity, l.price_subtotal AS sales,
                       CASE WHEN l.is_total_cost_computed THEN COALESCE(l.total_cost, 0)
                            ELSE l.qty * COALESCE((p.standard_price ->> o.company_id::text)::numeric, 0)
                       END AS cost,
                       0.0 AS wastage, 0.0 AS count_variance
                  FROM pos_order_line l
                  JOIN pos_order o ON o.id = l.order_id
                  JOIN pos_session s ON s.id = o.session_id
                  JOIN pos_config c ON c.id = s.config_id
                  JOIN product_product p ON p.id = l.product_id
                 WHERE c.is_supermarket_pos AND o.state IN ('paid', 'done')
            ),
            loss AS (
                SELECT m.id * 2 + 1 AS id,
                       CASE WHEN m.scrap_id IS NOT NULL THEN 'wastage' ELSE 'count' END AS kind,
                       m.date, m.company_id, m.product_id, NULL::integer AS order_id,
                       CASE WHEN {dest} THEN m.product_qty ELSE -m.product_qty END AS quantity,
                       0.0 AS sales, 0.0 AS cost,
                       CASE WHEN m.scrap_id IS NOT NULL THEN COALESCE(m.value, 0) ELSE 0.0 END AS wastage,
                       CASE WHEN m.scrap_id IS NOT NULL THEN 0.0
                            WHEN {dest} THEN COALESCE(m.value, 0) ELSE -COALESCE(m.value, 0)
                       END AS count_variance
                  FROM stock_move m
                  JOIN stock_location src ON src.id = m.location_id
                  JOIN stock_location dest ON dest.id = m.location_dest_id
                 WHERE m.state = 'done'
                   AND ((m.scrap_id IS NOT NULL AND {src})
                        OR (m.stores_count_id IS NOT NULL AND ({src} OR {dest})))
            ),
            lines AS (SELECT * FROM sale UNION ALL SELECT * FROM loss)
            SELECT x.id, x.kind, x.date, x.company_id, co.currency_id, x.product_id,
                   p.product_tmpl_id, t.categ_id, fs.id AS section_id, x.order_id, x.quantity,
                   x.sales, x.cost, x.sales - x.cost AS gross_margin, x.wastage, x.count_variance,
                   x.sales - x.cost - x.wastage + x.count_variance AS net_profit
              FROM lines x
              JOIN res_company co ON co.id = x.company_id
              JOIN product_product p ON p.id = x.product_id
              JOIN product_template t ON t.id = p.product_tmpl_id
         LEFT JOIN first_section fs ON fs.product_template_id = t.id
        """

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"CREATE OR REPLACE VIEW {self._table} AS ({self._query()})")
