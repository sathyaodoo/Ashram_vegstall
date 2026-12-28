# -*- coding: utf-8 -*-
"""Daily Sales & Margin: every sale of the day - all POS counters and
confirmed Sales Orders - with its cost and margin.

Sales are without GST, after discounts and loyalty rewards. Not sales, so
left out: advance payments and down payments (the items count on the day
they are delivered), gift cards, tips, and POS bills that only settle a
Sales Order (the Sales Order counts). Cost: the cost Odoo booked for the
POS line, or the item's current cost while the session is still open; for
Sales Orders the item's current cost.
"""
from odoo import _, api, fields, models

CHANNELS = [('pos', 'POS'), ('sale', 'Sales Order')]


class SanthigiriDailySales(models.Model):
    _name = 'santhigiri.daily.sales'
    _description = 'Daily Sales & Margin'
    _auto = False
    _order = 'date desc'
    _depends = {
        'pos.order': ['date_order', 'company_id', 'config_id', 'state', 'partner_id'],
        'pos.order.line': ['order_id', 'product_id', 'qty', 'price_subtotal', 'price_subtotal_incl',
                           'total_cost', 'is_total_cost_computed', 'is_reward_line'],
        'sale.order': ['date_order', 'company_id', 'state', 'partner_id'],
        'sale.order.line': ['order_id', 'product_id', 'product_uom_qty', 'price_subtotal', 'price_total',
                            'is_downpayment', 'display_type'],
    }

    date = fields.Date(readonly=True)
    channel = fields.Selection(CHANNELS, readonly=True)
    counter = fields.Char(string='Counter', readonly=True, help='POS counter, or "Sales Orders".')
    config_id = fields.Many2one('pos.config', string='POS Counter', readonly=True)
    company_id = fields.Many2one('res.company', readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Customer', readonly=True)
    product_id = fields.Many2one('product.product', string='Item', readonly=True)
    categ_id = fields.Many2one('product.category', string='Category', readonly=True)
    pos_order_id = fields.Many2one('pos.order', string='POS Bill', readonly=True)
    sale_order_id = fields.Many2one('sale.order', string='Sales Order', readonly=True)
    reference = fields.Char(readonly=True)
    quantity = fields.Float(digits='Product Unit', readonly=True)
    sales = fields.Monetary(string='Sales (excl. GST)', readonly=True)
    tax = fields.Monetary(string='GST', readonly=True)
    total = fields.Monetary(string='Sales (incl. GST)', readonly=True)
    cost = fields.Monetary(string='Cost', readonly=True)
    margin = fields.Monetary(readonly=True, help='Sales (excl. GST) - cost.')
    no_cost = fields.Boolean(string='No Cost', readonly=True,
                             help='Sold with no cost on the item: its margin is overstated.')

    @property
    def _table_query(self):
        return """
            WITH not_sales AS (
                SELECT d.res_id AS product_id FROM ir_model_data d
                 WHERE d.model = 'product.product'
                   AND (d.module, d.name) IN (('santhigiri_pos', 'product_advance_payment'),
                                              ('point_of_sale', 'product_product_tip'))
            ),
            pos AS (
                SELECT l.id * 2 AS id, 'pos' AS channel, o.date_order AS moment, o.company_id,
                       c.id AS config_id, c.name AS counter, o.partner_id, l.product_id,
                       o.id AS pos_order_id, NULL::integer AS sale_order_id, o.pos_reference AS reference,
                       l.qty AS quantity, l.price_subtotal AS sales,
                       l.price_subtotal_incl - l.price_subtotal AS tax, l.price_subtotal_incl AS total,
                       CASE WHEN l.is_total_cost_computed THEN COALESCE(l.total_cost, 0)
                            ELSE l.qty * COALESCE((p.standard_price ->> o.company_id::text)::numeric, 0)
                       END AS cost,
                       l.is_reward_line AS is_reward
                  FROM pos_order_line l
                  JOIN pos_order o ON o.id = l.order_id
                  JOIN pos_config c ON c.id = o.config_id
                  JOIN product_product p ON p.id = l.product_id
                  JOIN product_template t ON t.id = p.product_tmpl_id
                 WHERE o.state IN ('paid', 'done', 'invoiced')
                   AND l.sale_order_origin_id IS NULL
                   AND l.product_id NOT IN (SELECT product_id FROM not_sales)
                   AND (t.type != 'service' OR l.is_reward_line)
            ),
            so AS (
                SELECT l.id * 2 + 1 AS id, 'sale' AS channel, o.date_order AS moment, o.company_id,
                       NULL::integer AS config_id, 'Sales Orders' AS counter, o.partner_id, l.product_id,
                       NULL::integer AS pos_order_id, o.id AS sale_order_id, o.name AS reference,
                       l.product_uom_qty AS quantity, l.price_subtotal AS sales,
                       l.price_total - l.price_subtotal AS tax, l.price_total AS total,
                       l.product_uom_qty * COALESCE((p.standard_price ->> o.company_id::text)::numeric, 0) AS cost,
                       FALSE AS is_reward
                  FROM sale_order_line l
                  JOIN sale_order o ON o.id = l.order_id
                  JOIN product_product p ON p.id = l.product_id
                  JOIN product_template t ON t.id = p.product_tmpl_id
                 WHERE o.state = 'sale' AND l.display_type IS NULL AND NOT COALESCE(l.is_downpayment, FALSE)
                   AND t.type != 'service'
            ),
            lines AS (SELECT * FROM pos UNION ALL SELECT * FROM so)
            SELECT x.id, x.channel,
                   (x.moment AT TIME ZONE 'UTC' AT TIME ZONE COALESCE(cp.tz, 'Asia/Kolkata'))::date AS date,
                   x.company_id, co.currency_id, x.config_id, x.counter, x.partner_id, x.product_id,
                   t.categ_id, x.pos_order_id, x.sale_order_id, x.reference, x.quantity,
                   x.sales, x.tax, x.total, x.cost, x.sales - x.cost AS margin,
                   (x.cost = 0 AND x.sales != 0 AND NOT x.is_reward) AS no_cost
              FROM lines x
              JOIN res_company co ON co.id = x.company_id
              JOIN res_partner cp ON cp.id = co.partner_id
              JOIN product_product p ON p.id = x.product_id
              JOIN product_template t ON t.id = p.product_tmpl_id
        """

    # ------------------------------------------------------------------
    # Printed report
    # ------------------------------------------------------------------

    @api.model
    def _summary(self, date_from, date_to, company_ids):
        """Per day and counter, per category, and the items sold without a cost."""
        domain = [('date', '>=', date_from), ('date', '<=', date_to), ('company_id', 'in', company_ids)]
        rows = self.search(domain)

        def pct(margin, sales):
            return round(margin / sales * 100, 1) if sales > 0 else None

        def add(bucket, row):
            bucket['sales'] += row.sales
            bucket['tax'] += row.tax
            bucket['total'] += row.total
            bucket['cost'] += row.cost
            bucket['margin'] += row.margin

        def new():
            return {'sales': 0.0, 'tax': 0.0, 'total': 0.0, 'cost': 0.0, 'margin': 0.0, 'bills': set()}

        days, categories, no_cost, grand = {}, {}, {}, new()
        for row in rows:
            day = days.setdefault(row.date, {'counters': {}, 'total': new()})
            counter = day['counters'].setdefault(row.counter, new())
            bill = row.pos_order_id.id and ('p', row.pos_order_id.id) or ('s', row.sale_order_id.id)
            for bucket in (counter, day['total'], grand):
                add(bucket, row)
                bucket['bills'].add(bill)
            category = categories.setdefault(row.categ_id.display_name or _('Discounts & rewards'), new())
            add(category, row)
            if row.no_cost:
                item = no_cost.setdefault(row.product_id.display_name, {'quantity': 0.0, 'sales': 0.0})
                item['quantity'] += row.quantity
                item['sales'] += row.sales

        def finish(bucket):
            bucket['bills'] = len(bucket['bills']) if isinstance(bucket.get('bills'), set) else 0
            bucket['pct'] = pct(bucket['margin'], bucket['sales'])
            return bucket

        out_days = []
        for date in sorted(days):
            day = days[date]
            out_days.append({
                'date': date,
                'counters': [dict(finish(v), name=k) for k, v in sorted(day['counters'].items())],
                'total': finish(day['total']),
            })
        return {
            'days': out_days,
            'categories': sorted((dict(finish(v), name=k) for k, v in categories.items()),
                                 key=lambda c: -c['sales']),
            'no_cost': sorted(({'name': k, **v} for k, v in no_cost.items()), key=lambda i: -i['sales']),
            'grand': finish(grand),
        }


class SanthigiriDailySalesWizard(models.TransientModel):
    _name = 'santhigiri.daily.sales.wizard'
    _description = 'Print Daily Sales Report'

    date_from = fields.Date(string='From', required=True, default=fields.Date.context_today)
    date_to = fields.Date(string='To', required=True, default=fields.Date.context_today)
    company_ids = fields.Many2many('res.company', string='Companies', required=True,
                                   default=lambda self: self.env.companies)

    def action_print(self):
        self.ensure_one()
        return self.env.ref('santhigiri_sales.action_report_daily_sales').report_action(self)

    def _report_values(self):
        self.ensure_one()
        values = self.env['santhigiri.daily.sales']._summary(self.date_from, self.date_to, self.company_ids.ids)
        values['currency'] = self.company_ids[:1].currency_id
        return values
