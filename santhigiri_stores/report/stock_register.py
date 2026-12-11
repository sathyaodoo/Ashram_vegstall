# -*- coding: utf-8 -*-
from datetime import datetime, time

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StoresStockRegister(models.TransientModel):
    _name = 'stores.stock.register'
    _description = 'Stock Register'

    date_from = fields.Date(
        string='From Date', required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1),
    )
    date_to = fields.Date(
        string='To Date', required=True, default=fields.Date.context_today,
    )
    location_ids = fields.Many2many(
        comodel_name='stock.location', string='Departments',
        domain="[('is_stores_location', '=', True)]",
        help='Leave empty to report on every Stores location.',
    )
    categ_ids = fields.Many2many(
        comodel_name='product.category', string='Categories',
        help='Leave empty to report on every category.',
    )
    company_id = fields.Many2one(
        comodel_name='res.company', string='Company', required=True,
        default=lambda self: self.env.company,
    )

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for wizard in self:
            if wizard.date_from > wizard.date_to:
                raise UserError(_('The From Date must precede the To Date.'))

    def _get_locations(self):
        self.ensure_one()
        if self.location_ids:
            return self.location_ids
        return self.env['stock.location'].search([
            ('is_stores_location', '=', True),
            ('company_id', 'in', [self.company_id.id, False]),
        ])

    def _day_bound(self, date_value, end=False):
        """UTC datetime for the start or the end of a day in the user's tz."""
        tz = pytz.timezone(self.env.user.tz or 'UTC')
        naive = datetime.combine(date_value, time.max if end else time.min)
        return tz.localize(naive).astimezone(pytz.utc).replace(tzinfo=None)

    def _compute_register(self):
        """Opening + Receipt - Issues = Closing, per location and category.

        Opening is every completed move before ``date_from``; the period
        figures are the completed moves within the window. Everything is read
        from ``stock.move.line``, so the register can never drift from what
        the Inventory app reports. Only moves crossing the location boundary
        count: a move between sublocations is neither a receipt nor an issue.
        """
        self.ensure_one()
        locations = self._get_locations()
        if not locations:
            raise UserError(_(
                'No Stores locations found. Mark your Main Store and '
                'departments as Stores locations first.'
            ))
        date_from = self._day_bound(self.date_from)
        date_to = self._day_bound(self.date_to, end=True)

        move_line_model = self.env['stock.move.line']
        base_domain = [
            ('state', '=', 'done'),
            ('company_id', '=', self.company_id.id),
            ('date', '<=', date_to),
        ]
        if self.categ_ids:
            base_domain.append(('product_id.categ_id', 'child_of', self.categ_ids.ids))

        report = []
        for location in locations.sorted('complete_name'):
            incoming = move_line_model.search(base_domain + [
                ('location_dest_id', 'child_of', location.id),
                '!', ('location_id', 'child_of', location.id),
            ])
            outgoing = move_line_model.search(base_domain + [
                ('location_id', 'child_of', location.id),
                '!', ('location_dest_id', 'child_of', location.id),
            ])

            buckets = {}

            def _bucket(product):
                return buckets.setdefault(product, {
                    'product': product, 'opening': 0.0, 'receipt': 0.0, 'issue': 0.0,
                })

            for move_line, sign in [(ml, 1) for ml in incoming] + [(ml, -1) for ml in outgoing]:
                qty = move_line.product_uom_id._compute_quantity(
                    move_line.quantity, move_line.product_id.uom_id,
                )
                bucket = _bucket(move_line.product_id)
                if move_line.date < date_from:
                    bucket['opening'] += sign * qty
                elif sign > 0:
                    bucket['receipt'] += qty
                else:
                    bucket['issue'] += qty

            categories = {}
            for product, bucket in buckets.items():
                uom = product.uom_id
                if all(uom.is_zero(bucket[key]) for key in ('opening', 'receipt', 'issue')):
                    continue
                bucket['closing'] = bucket['opening'] + bucket['receipt'] - bucket['issue']
                categories.setdefault(product.categ_id, []).append(bucket)
            if not categories:
                continue

            category_blocks = [{
                'category': category,
                'rows': sorted(categories[category], key=lambda row: row['product'].display_name),
            } for category in sorted(categories, key=lambda c: c.complete_name)]

            report.append({
                'location': location,
                'categories': category_blocks,
                'totals': {
                    key: sum(row[key] for block in category_blocks for row in block['rows'])
                    for key in ('opening', 'receipt', 'issue', 'closing')
                },
            })
        return report

    def action_print(self):
        self.ensure_one()
        if not self._compute_register():
            raise UserError(_(
                'No stock movement in this period for the selected filters. '
                'Widen the date range or clear the filters.'
            ))
        return self.env.ref(
            'santhigiri_stores.action_report_stock_register'
        ).report_action(self)


class ReportStoresStockRegister(models.AbstractModel):
    _name = 'report.santhigiri_stores.report_stock_register'
    _description = 'Stock Register Report'

    @api.model
    def _get_report_values(self, docids, data=None):
        wizard = self.env['stores.stock.register'].browse(docids)[:1]
        return {
            'doc_ids': docids,
            'doc_model': 'stores.stock.register',
            'docs': wizard,
            'wizard': wizard,
            'register': wizard._compute_register() if wizard else [],
            'company': wizard.company_id if wizard else self.env.company,
        }
