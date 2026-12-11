# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.tools import format_date


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def _stores_expired_qty(self, location):
        """Stock of ``location`` (and below) in batches past their removal
        date, in the product's unit."""
        self.ensure_one()
        if not self.use_expiration_date:
            return 0.0
        quants = self.env['stock.quant'].sudo().search([
            ('product_id', '=', self.id),
            ('location_id', 'child_of', location.id),
            ('removal_date', '<=', fields.Datetime.now()),
        ])
        return sum(quants.mapped('quantity'))

    def _stores_usable_qty(self, location):
        """On hand in ``location`` (and below) that may still be used:
        expired batches left out."""
        self.ensure_one()
        on_hand = self.with_context(location=location.id).qty_available
        return on_hand - self._stores_expired_qty(location)


class StockMove(models.Model):
    _inherit = 'stock.move'

    stores_batches = fields.Char(
        string='Batch (Expiry)', compute='_compute_stores_batches',
        help='The batches this line moves, each with the expiry date it was received with.',
    )

    @api.depends('move_line_ids.lot_id', 'move_line_ids.quantity')
    def _compute_stores_batches(self):
        for move in self:
            parts = []
            for line in move.move_line_ids.filtered('lot_id'):
                lot = line.lot_id
                text = lot.name
                if lot.expiration_date:
                    text += _(' (exp %s)', format_date(self.env, lot.expiration_date))
                if len(move.move_line_ids) > 1:
                    text += ': %g' % line.quantity
                parts.append(text)
            move.stores_batches = ', '.join(parts)

    def _stores_take_batches(self):
        """Fill tracked moves from the batches at their source, nearest
        expiry first, expired ones included: a return or a write-off takes
        whatever is there."""
        Quant = self.env['stock.quant']
        for move in self.filtered(lambda m: m.has_tracking != 'none'):
            product = move.product_id
            missing = move.product_uom._compute_quantity(
                move.product_uom_qty - move.quantity, product.uom_id)
            if product.uom_id.compare(missing, 0) <= 0:
                continue
            for quant in Quant.search([
                ('product_id', '=', product.id),
                ('location_id', 'child_of', move.location_id.id),
                ('lot_id', '!=', False), ('quantity', '>', 0),
            ], order='removal_date, in_date, id'):
                free = quant.quantity - quant.reserved_quantity
                take = min(free, missing)
                if product.uom_id.compare(take, 0) <= 0:
                    continue
                self.env['stock.move.line'].create({
                    'move_id': move.id, 'picking_id': move.picking_id.id,
                    'product_id': product.id, 'product_uom_id': product.uom_id.id,
                    'lot_id': quant.lot_id.id, 'quantity': take,
                    'location_id': quant.location_id.id, 'location_dest_id': move.location_dest_id.id,
                })
                missing -= take
                if product.uom_id.compare(missing, 0) <= 0:
                    break

    def _stores_short_of_unexpired(self):
        """Tracked moves the reservation could not fill. Odoo reserves
        unexpired batches only (nearest expiry first with FEFO), so what is
        missing is short or expired; as lines for an error message."""
        lines = []
        for move in self.filtered(lambda m: m.has_tracking != 'none'):
            if move.product_uom.compare(move.quantity, move.product_uom_qty) >= 0:
                continue
            product = move.product_id
            expired = product._stores_expired_qty(move.location_id)
            lines.append(_(
                '%(item)s: needs %(need)s %(uom)s, %(have)s %(uom)s in unexpired batches%(expired)s',
                item=product.display_name, need=move.product_uom_qty,
                uom=move.product_uom.name, have=move.quantity,
                expired=_(' (%(qty)s %(uom)s expired: write it off)', qty=expired, uom=product.uom_id.name)
                if expired else '',
            ))
        return lines


class ResCompany(models.Model):
    _inherit = 'res.company'

    stores_expiry_alert_days = fields.Char(
        string='Expiry Alerts (days before)', default='15,7,3',
        help='Days before a batch expires on which an alert is sent, e.g. '
             '15,7,3. One more is sent on the day it expires.',
    )
    stores_expiry_alert_user_ids = fields.Many2many(
        comodel_name='res.users', relation='res_company_stores_expiry_alert_user_rel',
        column1='company_id', column2='user_id', string='Expiry Alerts To',
        help='Who gets the expiry alerts (inventory and sales staff). Empty: '
             'every Store Keeper of the company.',
    )

    def _stores_expiry_alert_days(self):
        """Alert thresholds, largest first, with 0 (the expiry day) last."""
        self.ensure_one()
        days = set()
        for part in (self.stores_expiry_alert_days or '').split(','):
            if part.strip().isdigit():
                days.add(int(part.strip()))
        days.add(0)
        return sorted(days, reverse=True)

    def _stores_expiry_alert_users(self):
        self.ensure_one()
        users = self.stores_expiry_alert_user_ids
        if not users:
            users = self.env.ref('santhigiri_stores.group_stores_keeper').user_ids
        return users.filtered(lambda u: self in u.company_ids and not u.share)


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    stores_days_left = fields.Integer(related='lot_id.stores_days_left', string='Days Left')


class StockLot(models.Model):
    _inherit = 'stock.lot'

    stores_expiry_alerted = fields.Char(
        string='Expiry Alerts Sent', copy=False, readonly=True,
        help='Thresholds (days before expiry) already alerted for this batch.',
    )
    stores_days_left = fields.Integer(
        string='Days Left', compute='_compute_stores_days_left',
        help='Days until the batch expires; negative once expired.',
    )

    @api.depends('expiration_date')
    def _compute_stores_days_left(self):
        today = fields.Date.context_today(self)
        for lot in self:
            lot.stores_days_left = (
                (fields.Datetime.context_timestamp(lot, lot.expiration_date).date() - today).days
                if lot.expiration_date else 0
            )

    @api.model
    def _alert_date_exceeded(self):
        """Batches in Stores locations get the Stores alerts (15 / 7 / 3
        days and the expiry day) instead of Odoo's single one on the alert
        date; Odoo's alert still covers every other batch. Same daily job."""
        self._stores_expiry_alerts()
        covered = self.env['stock.quant'].sudo().search([
            ('location_id.is_stores_location', '=', True), ('quantity', '>', 0),
            ('lot_id.product_expiry_reminded', '=', False),
        ]).lot_id
        covered.sudo().product_expiry_reminded = True
        return super()._alert_date_exceeded()

    @api.model
    def _stores_expiry_alerts(self):
        """One To-Do per alert user and batch each time a batch still in
        a Stores location crosses an alert threshold. A batch found late
        gets only the nearest threshold, never a backlog of them."""
        Quant = self.env['stock.quant'].sudo()
        todo = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        lot_model = self.env['ir.model']._get_id('stock.lot')
        for company in self.env['res.company'].sudo().search([]):
            thresholds = company._stores_expiry_alert_days()
            users = company._stores_expiry_alert_users()
            if not users:
                continue
            horizon = fields.Datetime.now() + timedelta(days=thresholds[0] + 1)
            quants = Quant.search([
                ('company_id', '=', company.id),
                ('location_id.is_stores_location', '=', True),
                ('quantity', '>', 0),
                ('lot_id.expiration_date', '!=', False),
                ('lot_id.expiration_date', '<=', horizon),
            ])
            for lot in quants.lot_id.with_company(company):
                days_left = lot.with_context(tz=users[:1].tz or self.env.context.get('tz')).stores_days_left
                sent = {int(d) for d in (lot.stores_expiry_alerted or '').split(',') if d.isdigit()}
                due = [t for t in thresholds if days_left <= t and t not in sent]
                if not due:
                    continue
                nearest = min(due)
                lot_quants = quants.filtered(lambda q: q.lot_id == lot)
                where = ', '.join('%s: %g %s' % (q.location_id.display_name, q.quantity, lot.product_id.uom_id.name)
                                  for q in lot_quants)
                summary = (_('Expired: %s', lot.product_id.display_name) if days_left <= 0
                           else _('Expires in %(days)s days: %(item)s', days=days_left, item=lot.product_id.display_name))
                note = _('Batch %(lot)s expires on %(date)s. In stock: %(where)s.',
                         lot=lot.name, date=format_date(self.env, lot.expiration_date), where=where)
                for user in users:
                    self.env['mail.activity'].sudo().create({
                        'res_model_id': lot_model,
                        'res_id': lot.id,
                        'activity_type_id': todo.id if todo else False,
                        'summary': summary,
                        'note': note,
                        'user_id': user.id,
                        'date_deadline': fields.Date.context_today(self),
                    })
                # Every threshold down to the nearest one counts as sent.
                sent |= {t for t in thresholds if t >= nearest}
                lot.sudo().stores_expiry_alerted = ','.join(str(t) for t in sorted(sent, reverse=True))
