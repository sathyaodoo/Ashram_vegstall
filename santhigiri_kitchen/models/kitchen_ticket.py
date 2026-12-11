# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .product import KITCHEN_STATIONS

TICKET_STATES = [
    ('new', 'New'),
    ('preparing', 'Preparing'),
    ('ready', 'Ready'),
    ('cancel', 'Cancelled'),
]
OPEN_STATES = ('new', 'preparing')

# How long a Ready ticket stays in the display's Done list (hours).
DONE_LIST_HOURS = 2


class KitchenTicket(models.Model):
    """What one table sent to one station in one go: the Kitchen or Juice
    display card that moves New -> Preparing -> Ready."""
    _name = 'kitchen.ticket'
    _description = 'Kitchen Ticket'
    _order = 'id'

    order_id = fields.Many2one('pos.order', string='POS Order', required=True,
                               ondelete='cascade', index=True, readonly=True)
    config_id = fields.Many2one(related='order_id.config_id', store=True)
    company_id = fields.Many2one(related='order_id.company_id', store=True, index=True)
    station = fields.Selection(KITCHEN_STATIONS, required=True, index=True, readonly=True)
    table_id = fields.Many2one(related='order_id.table_id', store=True)
    floor_id = fields.Many2one(related='order_id.table_id.floor_id', string='Floor', store=True)
    order_ref = fields.Char(related='order_id.pos_reference', string='Order Ref.')
    preset_id = fields.Many2one(related='order_id.preset_id', string='Order Type', store=True)
    name = fields.Char(string='For', readonly=True,
                       help='Table, or the order name for orders without a table.')
    waiter = fields.Char(readonly=True)
    note = fields.Text(readonly=True)
    state = fields.Selection(TICKET_STATES, default='new', required=True, index=True)
    date_preparing = fields.Datetime(string='Started', readonly=True)
    date_ready = fields.Datetime(string='Ready At', readonly=True)
    line_ids = fields.One2many('kitchen.ticket.line', 'ticket_id', string='Items', readonly=True)

    # ------------------------------------------------------------------
    # Display
    # ------------------------------------------------------------------

    @api.model
    def kitchen_display_data(self, station):
        """Open tickets of ``station`` for the current company, and the ones
        made Ready in the last hours (the Done list)."""
        since = fields.Datetime.now() - timedelta(hours=DONE_LIST_HOURS)
        tickets = self.search([
            ('station', '=', station),
            ('company_id', '=', self.env.company.id),
            '|', ('state', 'in', OPEN_STATES),
            '&', ('state', '=', 'ready'), ('date_ready', '>=', since),
        ])
        return [ticket._kitchen_display_values() for ticket in tickets]

    def _kitchen_display_values(self):
        self.ensure_one()
        preset = self.sudo().order_id.preset_id
        # Parcel and online orders are labelled so the cook packs them.
        parcel = preset.kitchen_status_board or preset.kitchen_online or preset.kitchen_parcel
        return {
            'id': self.id,
            'order_type': preset.name if parcel else '',
            'order_type_kind': 'online' if preset.kitchen_online else ('parcel' if parcel else ''),
            'name': self.name,
            'floor': self.floor_id.name or '',
            'tracking_number': self.order_id.tracking_number or '',
            'waiter': self.waiter or '',
            'note': self.note or '',
            'state': self.state,
            'create_date': fields.Datetime.to_string(self.create_date),
            'date_ready': fields.Datetime.to_string(self.date_ready) if self.date_ready else False,
            'lines': self._kitchen_display_lines(),
        }

    def _kitchen_display_lines(self):
        """Ticket items as the cook reads them: the same dish with the same
        note on one row, by name without the internal reference."""
        rows = {}
        for line in self.line_ids:
            key = (line.product_id.id, line.note or '', line.is_serve)
            row = rows.get(key)
            if row:
                row['qty'] += line.qty
                row['cancelled_qty'] += line.cancelled_qty
                continue
            rows[key] = {
                'id': line.id,
                'product': line.product_id.with_context(display_default_code=False).display_name,
                'qty': line.qty,
                'cancelled_qty': line.cancelled_qty,
                'note': line.note or '',
                'serve': line.is_serve,
            }
        return list(rows.values())

    def action_kitchen_next(self):
        """New -> Preparing -> Ready."""
        for ticket in self:
            if ticket.state == 'new':
                ticket.write({'state': 'preparing', 'date_preparing': fields.Datetime.now()})
            elif ticket.state == 'preparing':
                ticket.write({'state': 'ready', 'date_ready': fields.Datetime.now()})
                ticket._kitchen_notify_waiter()
            else:
                raise UserError(_('Ticket for %s is already %s.', ticket.name,
                                  dict(TICKET_STATES)[ticket.state]))
        self._kitchen_notify_display()
        return True

    def action_kitchen_recall(self):
        """Back from the Done list, when Ready was pressed by mistake."""
        self.filtered(lambda t: t.state == 'ready').write({'state': 'preparing', 'date_ready': False})
        self._kitchen_notify_display()
        return True

    # ------------------------------------------------------------------
    # Notifications
    # ------------------------------------------------------------------

    def _kitchen_notify_display(self):
        group = self.env.ref('santhigiri_kitchen.group_kitchen_user')
        for company in self.company_id:
            self.env['bus.bus']._sendone(group, 'KITCHEN_TICKETS', {
                'company_id': company.id,
                'stations': list(set(self.filtered(lambda t: t.company_id == company).mapped('station'))),
            })

    def _kitchen_notify_waiter(self):
        for ticket in self:
            items = ', '.join(
                '%g × %s' % (row['qty'] - row['cancelled_qty'], row['product'])
                for row in ticket._kitchen_display_lines() if row['qty'] > row['cancelled_qty']
            )
            ticket.config_id.sudo()._notify('KITCHEN_READY', {
                'ticket_id': ticket.id,
                'order_uuid': ticket.order_id.uuid,
                'name': ' · '.join(filter(None, [ticket.name, ticket.floor_id.name])),
                'station': dict(KITCHEN_STATIONS)[ticket.station],
                'items': items,
            })


class KitchenTicketLine(models.Model):
    _name = 'kitchen.ticket.line'
    _description = 'Kitchen Ticket Item'
    _order = 'id'

    ticket_id = fields.Many2one('kitchen.ticket', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='ticket_id.company_id', store=True)
    order_id = fields.Many2one(
        comodel_name='pos.order', string='Counted On', index=True,
        compute='_compute_order_id', store=True, readonly=False, precompute=True,
        help='The bill this item is counted as sent for: the ticket\'s, '
             'unless the dish was moved to another bill (split or merged tables).',
    )
    line_uuid = fields.Char(string='POS Line', index=True,
                            help='The order line this item is counted as sent for.')
    product_id = fields.Many2one('product.product', string='Dish', required=True)
    qty = fields.Float(string='Quantity', digits='Product Unit')
    cancelled_qty = fields.Float(string='Cancelled', digits='Product Unit')
    note = fields.Char()
    is_serve = fields.Boolean(
        string='Serve from Ready Food',
        help='Batch cooked dish: already cooked, only to be plated and served.',
    )

    @api.depends('ticket_id.order_id')
    def _compute_order_id(self):
        for line in self:
            line.order_id = line.ticket_id.order_id
