# -*- coding: utf-8 -*-
"""Data service behind the Item Ledger client view.

Everything is derived from completed ``stock.move.line`` records, exactly like
the printed Stock Register, so the screen can never drift from what the
Inventory app reports.

A ledger is always read for one *scope*: either a single Stores location or
every Stores location the user may see, taken together. Only movements
crossing the boundary of that scope count, so an issue from the Main Store to
the Kitchen is an issue when the scope is the Main Store, and an internal
shuffle - invisible - when the scope is the whole Stores.
"""
from datetime import datetime, time

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain

#: Roles that see every Stores location; a plain Department User only sees
#: the departments listed on their user.
ALL_LOCATION_GROUPS = (
    'santhigiri_stores.group_stores_keeper',
    'santhigiri_stores.group_stores_purchase_officer',
)


class StoresItemLedger(models.AbstractModel):
    _name = 'stores.item.ledger'
    _description = 'Item Ledger'

    # A single item can easily have thousands of lines. The drill down is a
    # reading aid, not an export, so it is capped and the screen says so.
    MOVE_LIMIT = 1000

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _check_ledger_access(self):
        if not self.env.user.has_group('santhigiri_stores.group_stores_department_user'):
            raise AccessError(_(
                'You need at least the Stores "Department User" access to '
                'read the Item Ledger.'
            ))

    def _user_tz(self):
        return pytz.timezone(self.env.user.tz or self.env.context.get('tz') or 'UTC')

    def _day_bound(self, date_value, end=False):
        """UTC datetime for the start or the end of a day in the user's tz."""
        naive = datetime.combine(
            fields.Date.to_date(date_value), time.max if end else time.min,
        )
        return self._user_tz().localize(naive).astimezone(pytz.utc).replace(tzinfo=None)

    def _localize(self, value):
        if not value:
            return False
        return fields.Datetime.context_timestamp(self, value).strftime('%Y-%m-%d %H:%M')

    def _stores_locations(self):
        user = self.env.user
        locations = self.env['stock.location'].search([
            ('is_stores_location', '=', True),
            ('company_id', 'in', self.env.companies.ids + [False]),
        ], order='complete_name')
        if not any(user.has_group(group) for group in ALL_LOCATION_GROUPS):
            locations &= user.stores_department_ids
        return locations

    def _prepare_options(self, options):
        """Normalise whatever the client sent into a trusted option dict."""
        options = dict(options or {})
        today = fields.Date.context_today(self)
        date_from = fields.Date.to_date(options.get('date_from')) or today.replace(day=1)
        date_to = fields.Date.to_date(options.get('date_to')) or today
        if date_from > date_to:
            raise UserError(_('The From Date must precede the To Date.'))

        locations = self._stores_locations()
        location = self.env['stock.location']
        if options.get('location_id'):
            # Only ever a location this user may see.
            location = locations.filtered(lambda l: l.id == int(options['location_id']))
        return {
            'date_from': date_from,
            'date_to': date_to,
            'dt_from': self._day_bound(date_from),
            'dt_to': self._day_bound(date_to, end=True),
            'location': location,
            'scope': location or locations,
            'consolidated': not location,
            'categ_ids': [int(cid) for cid in options.get('categ_ids') or []],
            'product_ids': [int(pid) for pid in options.get('product_ids') or []],
            'hide_empty': options.get('hide_empty', True),
            'moved_only': options.get('moved_only', False),
        }

    def _move_lines(self):
        # Access was checked and the scope narrowed to the user's own
        # locations above; the figures themselves are read as superuser so a
        # Department User does not need Inventory rights to see them.
        return self.env['stock.move.line'].sudo()

    def _base_domain(self, opts, with_product=True):
        domain = Domain([
            ('state', '=', 'done'),
            ('company_id', 'in', self.env.companies.ids),
        ])
        if opts['categ_ids']:
            domain &= Domain('product_id.categ_id', 'child_of', opts['categ_ids'])
        if with_product and opts['product_ids']:
            domain &= Domain('product_id', 'in', opts['product_ids'])
        return domain

    def _scope_domains(self, scope, base_domain):
        """Incoming and outgoing domains for a scope of locations.

        A move only counts when it crosses the boundary: both legs inside the
        scope is a reshuffle, not a receipt and not an issue.
        """
        inside_src = Domain('location_id', 'child_of', scope.ids)
        inside_dest = Domain('location_dest_id', 'child_of', scope.ids)
        return base_domain & inside_dest & ~inside_src, base_domain & inside_src & ~inside_dest

    def _period_domains(self, opts):
        """(before, window) date domains for Opening and the period."""
        before = Domain('date', '<', opts['dt_from'])
        window = Domain('date', '>=', opts['dt_from']) & Domain('date', '<=', opts['dt_to'])
        return before, window

    def _sum_quantity(self, domain):
        groups = self._move_lines()._read_group(domain, [], ['quantity_product_uom:sum'])
        return (groups[0][0] or 0.0) if groups else 0.0

    def _catalogue_product_ids(self, opts):
        """Every storable item, whether or not it ever moved."""
        domain = [('is_storable', '=', True)]
        if opts['categ_ids']:
            domain.append(('categ_id', 'child_of', opts['categ_ids']))
        if opts['product_ids']:
            domain.append(('id', 'in', opts['product_ids']))
        return self.env['product.product'].search(domain).ids

    def _aggregate(self, domain):
        """product id -> quantity, line count and last movement date."""
        groups = self._move_lines()._read_group(
            domain,
            groupby=['product_id'],
            aggregates=['quantity_product_uom:sum', '__count', 'date:max'],
        )
        return {
            product.id: {'qty': qty or 0.0, 'count': count or 0, 'last': last_date}
            for product, qty, count, last_date in groups
        }

    def _levels(self, scope, product_ids):
        """product id -> (min, max) from the reordering rules in scope."""
        groups = self.env['stock.warehouse.orderpoint'].sudo()._read_group(
            [('location_id', 'in', scope.ids), ('product_id', 'in', list(product_ids))],
            groupby=['product_id'],
            aggregates=['product_min_qty:sum', 'product_max_qty:sum'],
        )
        return {product.id: (low or 0.0, high or 0.0) for product, low, high in groups}

    # ------------------------------------------------------------------
    # Client entry points
    # ------------------------------------------------------------------
    @api.model
    def get_config(self):
        """Everything the screen needs to draw its filter bar."""
        self._check_ledger_access()
        locations = self._stores_locations()
        categories = self.env['product.category'].search_read(
            [], ['complete_name'], order='complete_name',
        )
        company = self.env.company
        today = fields.Date.context_today(self)
        default = next((l.id for l in locations if l.is_main_store), False)
        if not default and len(locations) == 1:
            default = locations.id
        return {
            'locations': [{
                'id': location.id,
                'name': location.complete_name,
                'code': location.dept_code or '',
                'is_main_store': location.is_main_store,
            } for location in locations],
            'categories': [{'id': c['id'], 'name': c['complete_name']} for c in categories],
            'default_location_id': default,
            'date_from': fields.Date.to_string(today.replace(day=1)),
            'date_to': fields.Date.to_string(today),
            'company_name': company.name,
            'currency': {
                'symbol': company.currency_id.symbol or '',
                'position': company.currency_id.position or 'before',
                'digits': company.currency_id.decimal_places,
            },
        }

    @api.model
    def get_ledger(self, options=None):
        """Opening + Receipt - Issue = Closing, one row per item."""
        self._check_ledger_access()
        opts = self._prepare_options(options)
        answer = {
            'rows': [],
            'totals': self._empty_totals(),
            'kpi': self._empty_kpi(),
            'meta': self._meta(opts),
        }
        if not opts['scope']:
            answer['meta']['warning'] = _(
                'No Stores location is available to you. Ask the Stores '
                'Manager to list your department on your user, or to tick '
                '"Stores Location" on the Main Store and departments.'
            )
            return answer

        base = self._base_domain(opts)
        incoming, outgoing = self._scope_domains(opts['scope'], base)
        before, window = self._period_domains(opts)

        opening_in = self._aggregate(incoming & before)
        opening_out = self._aggregate(outgoing & before)
        period_in = self._aggregate(incoming & window)
        period_out = self._aggregate(outgoing & window)

        product_ids = set(opening_in) | set(opening_out) | set(period_in) | set(period_out)
        if not opts['hide_empty'] and not opts['moved_only']:
            # Showing nil items means the whole catalogue, not just the part
            # of it that happened to move.
            product_ids |= set(self._catalogue_product_ids(opts))
        if not product_ids:
            return answer

        levels = self._levels(opts['scope'], product_ids)
        products = self.env['product.product'].browse(sorted(product_ids))
        rows = []
        for product in products:
            opening = (opening_in.get(product.id, {}).get('qty', 0.0)
                       - opening_out.get(product.id, {}).get('qty', 0.0))
            receipt = period_in.get(product.id, {}).get('qty', 0.0)
            issue = period_out.get(product.id, {}).get('qty', 0.0)
            closing = opening + receipt - issue
            uom = product.uom_id

            if opts['hide_empty'] and all(
                uom.is_zero(value) for value in (opening, receipt, issue, closing)
            ):
                continue
            moves = (period_in.get(product.id, {}).get('count', 0)
                     + period_out.get(product.id, {}).get('count', 0))
            if opts['moved_only'] and not moves:
                continue

            cost = product.standard_price or 0.0
            min_level, max_level = levels.get(product.id, (0.0, 0.0))
            last_dates = [
                bucket[product.id]['last']
                for bucket in (opening_in, opening_out, period_in, period_out)
                if bucket.get(product.id, {}).get('last')
            ]
            if closing < 0 or uom.is_zero(closing):
                status = 'out'
            elif min_level and closing < min_level:
                status = 'low'
            elif max_level and closing > max_level:
                # Ahead of "no movement" on purpose: stock sitting above the
                # level anyone asked for is the thing to act on.
                status = 'excess'
            elif not moves:
                status = 'idle'
            else:
                status = 'ok'

            rows.append({
                'id': product.id,
                'code': product.default_code or '',
                'name': product.name,
                'display_name': product.display_name,
                'category': product.categ_id.complete_name or '',
                'categ_id': product.categ_id.id or 0,
                'uom': uom.name or '',
                'hsn': product.l10n_in_hsn_code or '',
                'pack': product.stores_pack_size or '',
                'opening': uom.round(opening),
                'receipt': uom.round(receipt),
                'issue': uom.round(issue),
                'closing': uom.round(closing),
                'cost': cost,
                'opening_value': opening * cost,
                'receipt_value': receipt * cost,
                'issue_value': issue * cost,
                'closing_value': closing * cost,
                'min_level': min_level,
                'max_level': max_level,
                'moves': moves,
                'last_move': self._localize(max(last_dates)) if last_dates else False,
                'status': status,
            })

        rows.sort(key=lambda row: (row['category'], row['display_name']))
        totals = self._empty_totals()
        for row in rows:
            for key in totals:
                totals[key] += row[key]
        kpi = {
            'items': len(rows),
            'moves': sum(row['moves'] for row in rows),
            'ok_count': sum(1 for row in rows if row['status'] == 'ok'),
            'out_count': sum(1 for row in rows if row['status'] == 'out'),
            'low_count': sum(1 for row in rows if row['status'] == 'low'),
            'idle_count': sum(1 for row in rows if row['status'] == 'idle'),
            'excess_count': sum(1 for row in rows if row['status'] == 'excess'),
            'categories': len({row['categ_id'] for row in rows}),
        }
        kpi.update(totals)
        answer.update({'rows': rows, 'totals': totals, 'kpi': kpi})
        return answer

    def _movement_kind(self, line, is_in):
        if line.move_id.scrap_id:
            return 'wastage'
        if line.is_inventory:
            return 'adjustment'
        stores_kind = line.picking_id.picking_type_id.stores_kind
        if stores_kind == 'issue':
            return 'issue_in' if is_in else 'issue'
        if stores_kind == 'return':
            return 'return_in' if is_in else 'return'
        code = line.picking_code
        if code == 'incoming':
            return 'receipt'
        if code == 'outgoing':
            return 'delivery'
        if code == 'internal':
            return 'transfer' if is_in else 'transfer_out'
        return 'in' if is_in else 'out'

    @api.model
    def get_movements(self, product_id, options=None):
        """The running-balance detail behind one row of the ledger."""
        self._check_ledger_access()
        opts = self._prepare_options(options)
        product = self.env['product.product'].browse(int(product_id))
        empty = {
            'lines': [], 'opening': 0.0, 'closing': 0.0, 'truncated': False,
            'limit': self.MOVE_LIMIT, 'uom': '',
        }
        if not opts['scope'] or not product.exists():
            return empty

        base = self._base_domain(opts, with_product=False) & Domain('product_id', '=', product.id)
        incoming, outgoing = self._scope_domains(opts['scope'], base)
        before, window = self._period_domains(opts)

        opening = self._sum_quantity(incoming & before) - self._sum_quantity(outgoing & before)
        in_lines = self._move_lines().search(incoming & window)
        out_lines = self._move_lines().search(outgoing & window)
        in_ids = set(in_lines.ids)
        lines = (in_lines | out_lines).sorted(key=lambda line: (line.date or datetime.min, line.id))
        truncated = len(lines) > self.MOVE_LIMIT
        lines = lines[:self.MOVE_LIMIT]

        uom = product.uom_id
        cost = product.standard_price or 0.0
        balance = opening
        result = []
        for line in lines:
            is_in = line.id in in_ids
            qty = line.quantity_product_uom
            balance += qty if is_in else -qty
            counterpart = line.location_id if is_in else line.location_dest_id
            reason = ''
            if line.move_id.scrap_id:
                reason = ', '.join(line.move_id.scrap_id.scrap_reason_tag_ids.mapped('name'))
            elif line.picking_id.stores_return_reason:
                reason = line.picking_id.stores_return_reason
            result.append({
                'id': line.id,
                'date': self._localize(line.date),
                'reference': line.reference or line.picking_id.name or '',
                'origin': line.origin or '',
                'kind': self._movement_kind(line, is_in),
                'partner': line.picking_partner_id.display_name or '',
                'counterpart': counterpart.complete_name or '',
                'reason': reason,
                'lot': line.lot_id.name or '',
                'in_qty': qty if is_in else 0.0,
                'out_qty': 0.0 if is_in else qty,
                'balance': uom.round(balance),
                'value': qty * cost,
                'picking_id': line.picking_id.id or False,
            })
        return {
            'lines': result,
            'opening': uom.round(opening),
            'closing': uom.round(balance),
            'truncated': truncated,
            'limit': self.MOVE_LIMIT,
            'uom': uom.name or '',
        }

    @api.model
    def action_open_moves(self, product_id, options=None):
        """Drill through to the raw move lines behind a row."""
        self._check_ledger_access()
        opts = self._prepare_options(options)
        base = self._base_domain(opts, with_product=False) & Domain('product_id', '=', int(product_id))
        incoming, outgoing = self._scope_domains(opts['scope'], base)
        window = self._period_domains(opts)[1]
        line_ids = (
            self._move_lines().search(incoming & window)
            | self._move_lines().search(outgoing & window)
        ).ids
        product = self.env['product.product'].browse(int(product_id))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Movements - %s', product.display_name),
            'res_model': 'stock.move.line',
            # "views" is not optional: the web client reads action.views.
            'views': [(False, 'list'), (False, 'form')],
            'view_mode': 'list,form',
            'domain': [('id', 'in', line_ids)],
            'target': 'current',
        }

    @api.model
    def action_open_document(self, res_model, res_id):
        self._check_ledger_access()
        if res_model not in ('stock.picking', 'product.product'):
            raise UserError(_('This document cannot be opened from here.'))
        return {
            'type': 'ir.actions.act_window',
            'res_model': res_model,
            'res_id': int(res_id),
            'views': [(False, 'form')],
            'view_mode': 'form',
            'target': 'current',
        }

    @api.model
    def action_print_pdf(self, options=None):
        """Hand the current filters over to the printed Stock Register."""
        self._check_ledger_access()
        opts = self._prepare_options(options)
        wizard = self.env['stores.stock.register'].create({
            'date_from': opts['date_from'],
            'date_to': opts['date_to'],
            'location_ids': [fields.Command.set(opts['scope'].ids)],
            'categ_ids': [fields.Command.set(opts['categ_ids'])],
            'company_id': self.env.company.id,
        })
        return wizard.action_print()

    # ------------------------------------------------------------------
    # Shapes shared by the empty and the filled answers
    # ------------------------------------------------------------------
    def _empty_totals(self):
        return {
            'opening': 0.0, 'receipt': 0.0, 'issue': 0.0, 'closing': 0.0,
            'opening_value': 0.0, 'receipt_value': 0.0, 'issue_value': 0.0,
            'closing_value': 0.0,
        }

    def _empty_kpi(self):
        kpi = {
            'items': 0, 'moves': 0, 'ok_count': 0, 'out_count': 0,
            'low_count': 0, 'idle_count': 0, 'excess_count': 0, 'categories': 0,
        }
        kpi.update(self._empty_totals())
        return kpi

    def _meta(self, opts):
        return {
            'date_from': fields.Date.to_string(opts['date_from']),
            'date_to': fields.Date.to_string(opts['date_to']),
            'location_name': opts['location'].complete_name
                             if opts['location'] else _('All Stores Locations'),
            'consolidated': opts['consolidated'],
            'company_name': self.env.company.name,
            'printed_on': self._localize(fields.Datetime.now()),
            'warning': False,
        }
