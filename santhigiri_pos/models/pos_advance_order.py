# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError

ADVANCE_STATES = [
    ('booked', 'Booked'),
    ('delivered', 'Delivered'),
    ('cancelled', 'Cancelled'),
]


class PosAdvanceOrder(models.Model):
    """An order booked at a counter with part of the price paid now and the
    balance paid on delivery, all in the POS (no Sales Order).

    The money moves through ordinary POS orders on the *Advance Payment* item,
    whose income account is a liability (Advance from Customers):

    * booking: one paid POS order, +advance;
    * delivery: the POS order with the items, less the advance (-advance line);
    * cancellation: one paid POS order, -advance (the refund).

    So every session closes as usual, and the sale and its GST are booked
    when the items are delivered.
    """
    _name = 'pos.advance.order'
    _description = 'Advance Order'
    _inherit = ['mail.thread']
    _order = 'delivery_date, id'

    name = fields.Char(string='Reference', required=True, readonly=True, copy=False, default='/')
    state = fields.Selection(ADVANCE_STATES, required=True, default='booked', readonly=True,
                             tracking=True, index=True)
    company_id = fields.Many2one('res.company', required=True, readonly=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    config_id = fields.Many2one('pos.config', string='Booked At', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, readonly=True, index=True)
    phone = fields.Char(related='partner_id.phone')
    employee_id = fields.Many2one('hr.employee', string='Booked By', readonly=True)
    delivery_date = fields.Datetime(string='Delivery', required=True, tracking=True)
    note = fields.Text()
    line_ids = fields.One2many('pos.advance.order.line', 'advance_id', string='Items', readonly=True)
    amount_total = fields.Monetary(string='Order Total', compute='_compute_amounts', store=True)
    advance_amount = fields.Monetary(string='Advance Paid', readonly=True)
    balance = fields.Monetary(compute='_compute_amounts', store=True,
                              help='Due on delivery: order total less the advance.')
    booking_order_id = fields.Many2one('pos.order', string='Advance Receipt', readonly=True)
    settle_order_id = fields.Many2one('pos.order', string='Delivery Bill', readonly=True)
    cancel_order_id = fields.Many2one('pos.order', string='Advance Refund', readonly=True)
    cancel_reason_id = fields.Many2one('pos.control.reason', string='Cancel Reason', readonly=True)
    cancel_note = fields.Char(readonly=True)

    @api.depends('line_ids.price_subtotal_incl', 'advance_amount')
    def _compute_amounts(self):
        for advance in self:
            advance.amount_total = sum(advance.line_ids.mapped('price_subtotal_incl'))
            advance.balance = advance.amount_total - advance.advance_amount

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('pos.advance.order') or '/'
        return super().create(vals_list)

    def unlink(self):
        if self.filtered(lambda a: a.booking_order_id):
            raise UserError(_('An advance order with an advance paid cannot be deleted: cancel it at '
                              'the counter, which refunds the advance.'))
        return super().unlink()

    # ------------------------------------------------------------------
    # Counter
    # ------------------------------------------------------------------

    def _pos_vals(self):
        self.ensure_one()
        return {
            'id': self.id,
            'name': self.name,
            'partner_id': self.partner_id.id,
            'partner_name': self.partner_id.name,
            'phone': self.partner_id.phone or '',
            'config_name': self.config_id.name or '',
            'booking_ref': self.booking_order_id.pos_reference or '',
            'delivery_date': fields.Datetime.to_string(self.delivery_date),
            'note': self.note or '',
            'amount_total': self.amount_total,
            'advance_amount': self.advance_amount,
            'balance': self.balance,
            'lines': [{
                'product_id': line.product_id.id,
                'product_tmpl_id': line.product_id.product_tmpl_id.id,
                'name': line.product_id.display_name,
                'qty': line.qty,
                'price_unit': line.price_unit,
                'discount': line.discount,
                'note': line.note or '',
                'control_reason_id': line.control_reason_id.id,
                'control_note': line.control_note or '',
            } for line in self.line_ids],
        }

    @api.model
    def pos_list(self, config_id):
        """Booked advance orders of the counter's company, soonest delivery first."""
        config = self.env['pos.config'].browse(config_id)
        advances = self.search([('state', '=', 'booked'), ('company_id', '=', config.company_id.id)])
        return [advance._pos_vals() for advance in advances]

    # ------------------------------------------------------------------
    # From the paid POS orders
    # ------------------------------------------------------------------

    @api.model
    def _book_from_pos(self, order, data):
        lines = []
        for line in data.get('lines') or []:
            product = self.env['product.product'].browse(line.get('product_id')).exists()
            if not product or not line.get('qty'):
                continue
            lines.append(fields.Command.create({
                'product_id': product.id,
                'qty': line['qty'],
                'price_unit': line.get('price_unit') or 0.0,
                'discount': line.get('discount') or 0.0,
                'note': line.get('note') or False,
                'control_reason_id': line.get('control_reason_id') or False,
                'control_note': line.get('control_note') or False,
            }))
        if not lines:
            raise UserError(_('An advance order needs at least one item.'))
        if not order.partner_id:
            raise UserError(_('An advance order needs the customer.'))
        return self.sudo().create({
            'company_id': order.company_id.id,
            'config_id': order.config_id.id,
            'partner_id': order.partner_id.id,
            'employee_id': order.employee_id.id,
            'delivery_date': data.get('delivery_date') or fields.Datetime.now(),
            'note': data.get('note') or False,
            'line_ids': lines,
            'advance_amount': order.currency_id.round(order._advance_lines_amount()),
            'booking_order_id': order.id,
        })

    def _settle_from_pos(self, order):
        self.ensure_one()
        if self.state != 'booked':
            # Money was taken at the counter all the same: keep the link, say so.
            self.message_post(body=_('Delivered again on %(order)s while it was %(state)s.',
                                     order=order.pos_reference or order.name,
                                     state=dict(ADVANCE_STATES)[self.state]))
            return
        self.sudo().write({'state': 'delivered', 'settle_order_id': order.id})

    def _cancel_from_pos(self, order, reason_id=False, note=False):
        self.ensure_one()
        if self.state != 'booked':
            self.message_post(body=_('Advance refunded again on %s.', order.pos_reference or order.name))
        else:
            self.sudo().write({
                'state': 'cancelled', 'cancel_order_id': order.id,
                'cancel_reason_id': reason_id or False, 'cancel_note': note or False,
            })
        if reason_id:
            advance_line = order._advance_lines()[:1]
            self.env['pos.control.log'].sudo().create({
                'control_type': 'refund',
                'company_id': order.company_id.id,
                'config_id': order.config_id.id,
                'session_id': order.session_id.id,
                'order_id': order.id,
                'order_ref': order.pos_reference or order.name,
                'order_line_id': advance_line.id,
                'refunded_order_id': self.booking_order_id.id,
                'employee_id': order.employee_id.id,
                'user_id': order.user_id.id,
                'product_id': advance_line.product_id.id,
                'qty': advance_line.qty,
                'final_price': advance_line.price_unit,
                'amount': abs(order._advance_lines_amount()),
                'reason_id': reason_id,
                'note': ' '.join(filter(None, [self.name, note])),
            })


class PosAdvanceOrderLine(models.Model):
    _name = 'pos.advance.order.line'
    _description = 'Advance Order Item'

    advance_id = fields.Many2one('pos.advance.order', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='advance_id.company_id', store=True)
    currency_id = fields.Many2one(related='advance_id.currency_id')
    product_id = fields.Many2one('product.product', string='Item', required=True)
    qty = fields.Float(string='Quantity', digits='Product Unit', required=True)
    price_unit = fields.Float(string='Unit Price', digits='Product Price')
    discount = fields.Float(string='Discount %')
    note = fields.Char()
    control_reason_id = fields.Many2one('pos.control.reason', string='Reason')
    control_note = fields.Char(string='Reason Note')
    price_subtotal_incl = fields.Monetary(string='Total', compute='_compute_price', store=True)
    # For the "Items to Make" list.
    delivery_date = fields.Datetime(related='advance_id.delivery_date', store=True)
    state = fields.Selection(related='advance_id.state', store=True)
    partner_id = fields.Many2one(related='advance_id.partner_id', string='Customer')

    @api.depends('product_id', 'qty', 'price_unit', 'discount')
    def _compute_price(self):
        for line in self:
            company = line.company_id or self.env.company
            taxes = line.product_id.taxes_id.filtered(lambda t: t.company_id in company.parent_ids)
            price = line.price_unit * (1 - (line.discount or 0.0) / 100.0)
            line.price_subtotal_incl = taxes.compute_all(
                price, line.currency_id or company.currency_id, line.qty, product=line.product_id,
                partner=line.advance_id.partner_id)['total_included']
