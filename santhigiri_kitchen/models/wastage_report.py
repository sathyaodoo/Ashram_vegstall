# -*- coding: utf-8 -*-
"""Overall Wastage: every loss in one report - Stores and Supermarket
wastage entries, kitchen leftovers thrown away at the day close, and
damaged stock scrapped - by area, reason, item and date, in quantity and
value (quantity x cost)."""
from odoo import fields, models, tools

SOURCES = [
    ('wastage', 'Wastage Entry'),
    ('day_close', 'Kitchen Day Close'),
    ('damage', 'Damage Report'),
]
AREAS = [
    ('stores', 'Main Store'),
    ('kitchen', 'Kitchen'),
    ('bakery', 'Bakery'),
    ('supermarket', 'Supermarket'),
]
DAMAGE_REASON_LABELS = {
    'broken': 'Broken / Leaking', 'handling': 'Handling Damage', 'transit': 'Damaged in Transit',
    'spoiled': 'Spoiled', 'expired': 'Expired', 'ageing': 'Unsold Ageing Stock',
}


class WastageReport(models.Model):
    _name = 'santhigiri.wastage.report'
    _description = 'Overall Wastage'
    _auto = False
    _order = 'date desc'

    date = fields.Date(readonly=True)
    source = fields.Selection(SOURCES, string='Recorded In', readonly=True)
    area = fields.Selection(AREAS, readonly=True)
    company_id = fields.Many2one('res.company', readonly=True)
    location_id = fields.Many2one('stock.location', string='Location', readonly=True)
    product_id = fields.Many2one('product.product', string='Item', readonly=True)
    categ_id = fields.Many2one('product.category', string='Item Category', readonly=True)
    uom_id = fields.Many2one('uom.uom', string='Unit', readonly=True)
    reason = fields.Char(readonly=True)
    quantity = fields.Float(digits='Product Unit', readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    value = fields.Monetary(string='Value', readonly=True, help='Quantity x cost of the item.')

    def _location_ids(self, xmlid):
        location = self.env.ref(xmlid, raise_if_not_found=False)
        return location.id if location else 0

    @property
    def _table_query(self):
        bakery = self._location_ids('santhigiri_stores.location_bakery')
        departments = self._location_ids('santhigiri_stores.location_departments')
        damage_reason = ' '.join(
            "WHEN '%s' THEN '%s'" % (key, label.replace("'", "''")) for key, label in DAMAGE_REASON_LABELS.items())
        return f"""
            SELECT row_number() OVER (ORDER BY w.date, w.product_id) AS id, w.*,
                   pt.categ_id, pt.uom_id,
                   CASE
                       WHEN {bakery} > 0 AND position('/{bakery}/' in '/' || loc.parent_path) > 0 THEN 'bakery'
                       WHEN {departments} > 0 AND position('/{departments}/' in '/' || loc.parent_path) > 0 THEN 'kitchen'
                       WHEN wh.code = 'SMKT' THEN 'supermarket'
                       ELSE 'stores'
                   END AS area
              FROM (
                -- Stores / Supermarket wastage entries (not those made by a damage report)
                SELECT 'wastage' AS source, s.date_done::date AS date, s.company_id, s.product_id,
                       s.location_id, mv.qty AS quantity,
                       COALESCE(NULLIF(ABS(mv.value), 0),
                                mv.qty * COALESCE((pp.standard_price ->> s.company_id::text)::numeric, 0)) AS value,
                       tag.name AS reason
                  FROM stock_scrap s
                  JOIN (SELECT scrap_id, SUM(product_qty) AS qty, SUM(value) AS value
                          FROM stock_move WHERE scrap_id IS NOT NULL AND state = 'done'
                         GROUP BY scrap_id) mv ON mv.scrap_id = s.id
                  JOIN product_product pp ON pp.id = s.product_id
                  LEFT JOIN LATERAL (
                        SELECT t.name ->> 'en_US' AS name
                          FROM stock_scrap_stock_scrap_reason_tag_rel r
                          JOIN stock_scrap_reason_tag t ON t.id = r.stock_scrap_reason_tag_id
                         WHERE r.stock_scrap_id = s.id
                         ORDER BY t.sequence, t.id LIMIT 1) tag ON TRUE
                 WHERE s.state = 'done'
                   AND NOT EXISTS (SELECT 1 FROM stock_scrap_stores_damage_rel d WHERE d.stock_scrap_id = s.id)
                UNION ALL
                -- Kitchen leftovers thrown away at the day close
                SELECT 'day_close', l.date, l.company_id, l.product_id, l.location_id,
                       l.wastage_qty, l.wastage_value, t.name ->> 'en_US'
                  FROM kitchen_day_close_line l
                  JOIN kitchen_day_close c ON c.id = l.close_id
                  LEFT JOIN stock_scrap_reason_tag t ON t.id = l.wastage_reason_id
                 WHERE c.state = 'done' AND l.wastage_qty > 0
                UNION ALL
                -- Damaged stock scrapped
                SELECT 'damage', COALESCE(l.date, d.date), d.company_id, l.product_id,
                       COALESCE(l.location_id, d.location_id), l.quantity, l.value,
                       CASE l.reason {damage_reason} ELSE l.reason END
                  FROM stores_damage_line l
                  JOIN stores_damage d ON d.id = l.damage_id
                 WHERE d.state = 'done' AND l.disposition = 'scrap'
              ) w
              JOIN product_product p ON p.id = w.product_id
              JOIN product_template pt ON pt.id = p.product_tmpl_id
              LEFT JOIN stock_location loc ON loc.id = w.location_id
              LEFT JOIN stock_warehouse wh ON wh.id = loc.warehouse_id
        """
