# -*- coding: utf-8 -*-
import json
from collections import defaultdict
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare

#: How long a customer can cancel what they just ordered by QR code (seconds).
SELF_CANCEL_SECONDS = 120

OPEN_TICKET_STATES = ('new', 'preparing')


#: Hours a token stays on the Order Status screen once it is ready, when
#: nobody taps Picked Up.
STATUS_READY_HOURS = 2
#: Orders older than this are left off the Order Status screen.
STATUS_ORDER_HOURS = 12


class PosOrder(models.Model):
    _inherit = 'pos.order'

    # The last QR submission: what it sent to the kitchen, and until when
    # the customer can cancel it from their phone.
    self_cancel_deadline = fields.Datetime(string='QR Cancel Until', copy=False, readonly=True)
    self_cancel_ticket_ids = fields.Many2many(
        'kitchen.ticket', 'pos_order_self_cancel_ticket_rel', 'order_id', 'ticket_id',
        string='Last QR Tickets', copy=False, readonly=True)

    online_order_ref = fields.Char(
        string='Online Order No.', copy=False, index='btree_not_null',
        help='Swiggy / Zomato order number.',
    )
    kitchen_picked_up = fields.Datetime(
        string='Picked Up At', copy=False, readonly=True,
        help='When the customer or the delivery partner collected the order '
             'at the pickup counter.',
    )

    @api.model
    def sync_from_ui(self, orders):
        result = super().sync_from_ui(orders)
        # A dish put on a table order is no longer free for other tables.
        sessions = self.env['pos.session'].sudo().browse(
            {order['session_id'] for order in orders if isinstance(order.get('session_id'), int)})
        companies = sessions.config_id.filtered('is_kitchen_pos').company_id
        if companies:
            self.env['pos.config']._kitchen_notify_availability(companies)
        return result

    # ------------------------------------------------------------------
    # Sending to the station displays
    # ------------------------------------------------------------------

    def kitchen_send(self, options=None):
        """The waiter's "Send" button: put what the kitchen has not seen yet
        on the station displays.

        What to send is worked out here, from the order as saved and the
        tickets already sent, so a table ordered both by QR code and by the
        waiter never reaches the kitchen twice. ``options``:

        * ``cancel_all``: the order is being deleted, take everything off.
        * ``internal_note`` / ``general_customer_note``: order notes that
          changed, shown on the new tickets.
        """
        self.ensure_one()
        self.check_access('write')
        options = options or {}
        order = self.sudo()
        if not order.config_id.is_kitchen_pos:
            return False
        order_note = ' / '.join(filter(None, [
            self._kitchen_note_text(options.get('internal_note')),
            options.get('general_customer_note'),
        ]))
        order._kitchen_send_unsent(cancel_all=options.get('cancel_all'), order_note=order_note)
        return True

    def _kitchen_send_unsent(self, cancel_all=False, order_note=None, waiter=None):
        """Bring the station tickets in line with the order: new dishes and
        added quantities make a ticket per station, quantities taken off are
        struck through on the open tickets, changed notes are updated.

        Returns the tickets created.
        """
        self.ensure_one()
        Ticket = self.env['kitchen.ticket'].sudo()
        TicketLine = self.env['kitchen.ticket.line'].sudo()
        sent_lines = TicketLine.search([('order_id', '=', self.id)], order='id')
        sent = defaultdict(float)
        sent_note = {}
        for line in sent_lines:
            sent[line.line_uuid] += line.qty - line.cancelled_qty
            sent_note[line.line_uuid] = line.note or ''

        new_lines = defaultdict(list)
        to_cancel = {}
        note_updates = {}
        current = set()
        for line in self.lines:
            product = line.product_id
            if product.kitchen_item_type != 'dish' or line.qty < 0:
                continue
            current.add(line.uuid)
            qty = 0.0 if cancel_all else line.qty
            note = self._kitchen_line_note({'note': line.note, 'customer_note': line.customer_note})
            diff = qty - sent[line.uuid]
            if float_compare(diff, 0.0, precision_rounding=product.uom_id.rounding) > 0:
                new_lines[product.kitchen_station or 'kitchen'].append({
                    'line_uuid': line.uuid,
                    'product_id': product.id,
                    'qty': diff,
                    'note': note,
                    'is_serve': product.dish_preparation == 'batch',
                })
            elif float_compare(diff, 0.0, precision_rounding=product.uom_id.rounding) < 0:
                to_cancel[line.uuid] = -diff
            if line.uuid in sent_note and sent_note[line.uuid] != note and qty > 0:
                note_updates[line.uuid] = note
        for uuid, qty in sent.items():
            if uuid not in current and qty > 0:
                to_cancel[uuid] = qty

        touched = created = Ticket
        for station, lines in new_lines.items():
            created |= Ticket.create({
                'order_id': self.id,
                'station': station,
                'name': self._kitchen_ticket_name(),
                'waiter': waiter or self._kitchen_waiter_name(),
                'note': order_note or False,
                'line_ids': [(0, 0, vals) for vals in lines],
            })
        touched |= created

        # Taken off the order before it was cooked: strike it through on the
        # open tickets, newest first. Ready ones have already gone out.
        for uuid, qty in to_cancel.items():
            for line in sent_lines.filtered(
                    lambda l: l.line_uuid == uuid and l.ticket_id.state in OPEN_TICKET_STATES).sorted('id', reverse=True):
                if qty <= 0:
                    break
                cancel = min(line.qty - line.cancelled_qty, qty)
                line.cancelled_qty += cancel
                qty -= cancel
                touched |= line.ticket_id
        for ticket in touched.filtered(lambda t: t.state in OPEN_TICKET_STATES):
            if all(line.cancelled_qty >= line.qty for line in ticket.line_ids):
                ticket.state = 'cancel'

        for uuid, note in note_updates.items():
            open_lines = sent_lines.filtered(
                lambda l: l.line_uuid == uuid and l.ticket_id.state in OPEN_TICKET_STATES)
            open_lines.note = note
            touched |= open_lines.ticket_id

        if touched:
            touched._kitchen_notify_display()
        return created

    @api.model
    def kitchen_lines_moved(self, moves):
        """Dishes the POS moved to another bill - split bill, merged or
        unmerged tables - stay sent: what the kitchen has of them now counts
        for the line they moved to, so neither bill sends or cancels them.

        ``moves``: [{'from': line uuid, 'to': line uuid, 'qty': moved}].
        Returns the moves whose new line is not saved yet, to try again.
        """
        Line = self.env['pos.order.line']
        TicketLine = self.env['kitchen.ticket.line'].sudo()
        pending = []
        for move in moves:
            dest = Line.search([('uuid', '=', move['to'])], limit=1)
            if not dest:
                pending.append(move)
                continue
            src_orders = Line.search([('uuid', '=', move['from'])]).order_id
            (dest.order_id | src_orders).check_access('write')
            qty = move['qty']
            for line in TicketLine.search([('line_uuid', '=', move['from'])], order='id desc'):
                left = line.qty - line.cancelled_qty
                if qty <= 0:
                    break
                if left <= 0:
                    continue
                if left <= qty:
                    line.write({'line_uuid': dest.uuid, 'order_id': dest.order_id.id})
                else:
                    # Part of it moved: one row per bill, the cook still
                    # sees them as one (the display merges them).
                    line.copy({
                        'ticket_id': line.ticket_id.id,
                        'qty': qty,
                        'cancelled_qty': 0.0,
                        'line_uuid': dest.uuid,
                        'order_id': dest.order_id.id,
                    })
                    line.qty -= qty
                qty -= min(left, qty)
        return pending

    def _kitchen_mark_sent(self):
        """Record every line as sent in the order's preparation change, the
        way the POS does after "Send", so the waiter's POS does not offer to
        send QR-ordered dishes again."""
        self.ensure_one()
        lines = {}
        for line in self.lines:
            lines[line.uuid] = {
                'uuid': line.uuid,
                'product_id': line.product_id.id,
                'name': line.full_product_name or line.product_id.display_name,
                'basic_name': line.product_id.name,
                'display_name': line.product_id.display_name,
                'attribute_value_names': line.attribute_value_ids.mapped('name'),
                'isCombo': bool(line.combo_line_ids),
                'combo_parent_uuid': line.combo_parent_id.uuid or False,
                'note': line.note or '[]',
                'customer_note': line.customer_note or '',
                'quantity': line.qty,
            }
        self.last_order_preparation_change = json.dumps({
            'lines': lines,
            'general_customer_note': self.general_customer_note or '',
            'internal_note': self.internal_note or '',
            'sittingMode': self.preset_id.id or 0,
            'metadata': {'serverDate': fields.Datetime.to_string(fields.Datetime.now())},
        })

    # ------------------------------------------------------------------
    # QR (self) orders
    # ------------------------------------------------------------------

    def _kitchen_after_self_order(self, qty_before):
        """A customer ordered from the table QR code: refuse dishes that are
        sold out, send the rest straight to the stations and tell the waiter.

        ``qty_before``: {product id: quantity} on the order before this
        submission, so only what the customer added is checked.
        """
        for order in self.sudo():
            config = order.config_id
            if not config.is_kitchen_pos:
                continue
            order._kitchen_check_self_order_stock(qty_before)
            tickets = order._kitchen_send_unsent(
                order_note=order.general_customer_note or False, waiter=_('QR order'))
            order._kitchen_mark_sent()
            order.self_cancel_ticket_ids = tickets
            order.self_cancel_deadline = (
                fields.Datetime.now() + timedelta(seconds=SELF_CANCEL_SECONDS) if tickets else False)
            if tickets:
                items = ', '.join(
                    '%g × %s' % (row['qty'], row['product'])
                    for ticket in tickets for row in ticket._kitchen_display_lines()
                )
                config._notify('KITCHEN_SELF_ORDER', {
                    'name': order._kitchen_ticket_name(),
                    'floor': order._kitchen_table().floor_id.name or '',
                    'items': items,
                })

    def _kitchen_cancel_last_self_order(self):
        """The customer cancels, from their phone, what they just ordered:
        take those dishes off the bill and off the kitchen tickets. Only
        within SELF_CANCEL_SECONDS of ordering, and only while unpaid."""
        self.ensure_one()
        order = self.sudo()
        if order.state != 'draft':
            raise UserError(_('This order is already paid and cannot be cancelled.'))
        if not order.self_cancel_deadline or order.self_cancel_deadline < fields.Datetime.now():
            raise UserError(_('Sorry, it is too late to cancel: the kitchen has started. Please ask the waiter.'))
        tickets = order.self_cancel_ticket_ids.filtered(lambda t: t.state != 'cancel')
        to_remove = defaultdict(float)
        for line in tickets.line_ids:
            to_remove[line.line_uuid] += line.qty - line.cancelled_qty
        items = []
        for pos_line in order.lines.filtered(lambda l: to_remove.get(l.uuid, 0) > 0):
            qty = min(to_remove[pos_line.uuid], pos_line.qty)
            items.append('%g × %s' % (qty, pos_line.product_id.name))
            if float_compare(pos_line.qty - qty, 0, precision_rounding=pos_line.product_uom_id.rounding) <= 0:
                pos_line.unlink()
            else:
                pos_line.qty -= qty
        # The kitchen tickets follow the bill: their dishes are cancelled.
        order._kitchen_send_unsent(waiter=_('QR order'))
        order._kitchen_mark_sent()
        order.self_cancel_ticket_ids = False
        order.self_cancel_deadline = False
        config = order.config_id
        if items:
            config._notify('KITCHEN_SELF_ORDER', {
                'name': order._kitchen_ticket_name(),
                'floor': order._kitchen_table().floor_id.name or '',
                'items': ', '.join(items),
                'cancelled': True,
            })
        if not order.lines:
            order.remove_from_ui([order.id])
        else:
            order.recompute_prices()
            order._send_notification(order)
        return order

    def _load_pos_self_data_fields(self, config):
        return super()._load_pos_self_data_fields(config) + ['self_cancel_deadline']

    def _kitchen_check_self_order_stock(self, qty_before):
        self.ensure_one()
        added = defaultdict(float)
        for line in self.lines:
            if line.product_id.kitchen_item_type == 'dish':
                added[line.product_id] += line.qty
        for product, qty in qty_before.items():
            added[self.env['product.product'].browse(product)] -= qty
        added = {product: qty for product, qty in added.items() if qty > 0}
        if not added:
            return
        # Counts this order's dishes too: below zero means not enough.
        left = self.config_id.kitchen_pos_availability(clamp=False)
        sold_out = [
            product.name for product in added
            if left.get(product.product_tmpl_id.id, 0) < 0
        ]
        if sold_out:
            raise UserError(_(
                'Sorry, not enough left of: %s. Please choose another dish or ask the waiter.',
                ', '.join(sold_out),
            ))

    # ------------------------------------------------------------------
    # Order Status screen (pickup counter)
    # ------------------------------------------------------------------

    @api.model
    def _kitchen_check_status_access(self):
        user = self.env.user
        if not (user.has_group('santhigiri_kitchen.group_kitchen_user')
                or user.has_group('point_of_sale.group_pos_user')):
            raise AccessError(_('Only kitchen and counter staff use the Order Status screen.'))

    @api.model
    def kitchen_status_board_data(self):
        """Tokens of the pickup order types (Takeaway, Swiggy, Zomato) for
        the Order Status screen: Preparing while a station still works on
        the order, Ready once every station has made its part ready, until
        the order is picked up."""
        self._kitchen_check_status_access()
        now = fields.Datetime.now()
        tickets = self.env['kitchen.ticket'].sudo().search([
            ('company_id', '=', self.env.company.id),
            ('create_date', '>=', now - timedelta(hours=STATUS_ORDER_HOURS)),
            ('order_id.preset_id.kitchen_status_board', '=', True),
            ('order_id.kitchen_picked_up', '=', False),
        ])
        result = []
        for order, order_tickets in tickets.grouped('order_id').items():
            live = order_tickets.filtered(lambda t: t.state != 'cancel')
            if not live:
                continue
            ready = all(ticket.state == 'ready' for ticket in live)
            date_ready = max(live.mapped('date_ready')) if ready else False
            if ready and date_ready < now - timedelta(hours=STATUS_READY_HOURS):
                continue
            result.append({
                'id': order.id,
                'token': order.tracking_number or order.pos_reference or str(order.id),
                'order_type': order.preset_id.name or '',
                'detail': order.online_order_ref or order.floating_order_name or '',
                'state': 'ready' if ready else 'preparing',
                'create_date': fields.Datetime.to_string(min(live.mapped('create_date'))),
                'date_ready': fields.Datetime.to_string(date_ready) if ready else False,
            })
        return result

    def action_kitchen_picked_up(self):
        """Counter staff: the customer or the delivery partner took it."""
        self._kitchen_check_status_access()
        orders = self.sudo().filtered(
            lambda o: o.company_id in self.env.companies and not o.kitchen_picked_up)
        orders.write({'kitchen_picked_up': fields.Datetime.now()})
        self.env['kitchen.ticket'].sudo().search([('order_id', 'in', orders.ids)])._kitchen_notify_display()
        return True

    def action_kitchen_picked_up_undo(self):
        """Picked Up tapped on the wrong token."""
        self._kitchen_check_status_access()
        orders = self.sudo().filtered(lambda o: o.company_id in self.env.companies)
        orders.write({'kitchen_picked_up': False})
        self.env['kitchen.ticket'].sudo().search([('order_id', 'in', orders.ids)])._kitchen_notify_display()
        return True

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _kitchen_table(self):
        self.ensure_one()
        table = self.table_id
        if not table and 'self_ordering_table_id' in self._fields:
            table = self.self_ordering_table_id
        return table

    def _kitchen_ticket_name(self):
        """What the cook calls the order: "Table 3", else its tab name."""
        self.ensure_one()
        table = self._kitchen_table()
        if table:
            return _('Table %s', table.table_number)
        if self.online_order_ref:
            return '%s %s' % (self.preset_id.name or '', self.online_order_ref)
        return self.floating_order_name or _('Order %s', self.tracking_number)

    def _kitchen_waiter_name(self):
        self.ensure_one()
        return self.employee_id.name or self.user_id.name

    @api.model
    def _kitchen_line_note(self, change):
        return ' / '.join(filter(None, [
            self._kitchen_note_text(change.get('note')),
            change.get('customer_note'),
        ]))

    @api.model
    def _kitchen_note_text(self, note):
        """POS notes are a JSON list of tags ``[{"text": ..}]`` or plain text."""
        if not note:
            return ''
        if isinstance(note, str):
            try:
                note = json.loads(note)
            except ValueError:
                return note
        if isinstance(note, list):
            return ', '.join(n.get('text', '') if isinstance(n, dict) else str(n) for n in note)
        return str(note)
