# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta, timezone

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .fy_sequence import next_number

#: Validating a transfer moves real stock, so it belongs to the Store Keeper.
VALIDATE_GROUP = 'stock.group_stock_user'

#: Receipts are numbered REC/26-27/0001 rather than by operation type, so the
#: goods coming in read like the Indent and the Purchase Order behind them.
RECEIPT_SEQUENCE = 'stores.stock.receipt'
RECEIPT_TAG = 'REC'

STORES_KINDS = [
    ('issue', 'Store Issue'),
    ('return', 'Department Return'),
]


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    stores_kind = fields.Selection(
        selection=STORES_KINDS, string='Stores Operation',
        help='Marks the operation type the Stores app uses for issues to '
             'departments and returns from them.',
    )

    @api.model
    def _stores_get_type(self, kind, company):
        """Operation type for a Stores issue or return in ``company``."""
        picking_type = self.search([
            ('stores_kind', '=', kind),
            ('company_id', '=', company.id),
        ], limit=1)
        if not picking_type:
            # Fall back to the warehouse's own internal transfer.
            picking_type = self.search([
                ('code', '=', 'internal'),
                ('company_id', '=', company.id),
            ], limit=1)
        if not picking_type:
            raise UserError(_(
                'No internal operation type is configured for %(company)s. '
                'Check the warehouse setup in Inventory.',
                company=company.display_name,
            ))
        return picking_type


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    # The bill the goods arrived with. Kept on the receipt itself because the
    # paper often turns up with the delivery, before anyone raises the vendor
    # bill in Invoicing.
    bill_no = fields.Char(string='Bill No', copy=False, tracking=True)
    bill_date = fields.Date(string='Bill Date', copy=False, tracking=True)
    stores_requisition_id = fields.Many2one(
        comodel_name='stores.requisition', string='Requisition', copy=False,
        readonly=True, index='btree_not_null', ondelete='set null',
    )
    stores_kind = fields.Selection(
        related='picking_type_id.stores_kind', string='Stores Operation',
    )
    stores_return_reason = fields.Char(
        string='Return Reason', copy=False,
        help='Why the department sent the material back.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # Core reads the number off the operation type's own sequence,
            # which knows nothing about the financial year.
            if vals.get('name', '/') != '/':
                continue
            picking_type = self.env['stock.picking.type'].browse(
                vals.get('picking_type_id')
                or self.default_get(['picking_type_id']).get('picking_type_id')
            )
            if picking_type.code != 'incoming':
                continue
            name = next_number(
                self.with_company(
                    vals.get('company_id') or picking_type.company_id
                    or self.env.company
                ),
                RECEIPT_SEQUENCE, RECEIPT_TAG, vals.get('scheduled_date'),
            )
            if name:
                vals['name'] = name
        return super().create(vals_list)

    def button_validate(self):
        """Only inventory roles move stock, and never more than was bought.

        Core grants purchase.group_purchase_user rights on stock.picking so
        buyers can follow their receipts. That also lets a Purchase Officer
        validate one, which the Stores roles reserve for the Store Keeper.
        """
        if not self.env.su and not self.env.user.has_group(VALIDATE_GROUP):
            raise AccessError(_(
                'Only the Store Keeper validates receipts and transfers. '
                'Ask them to process %(names)s.',
                names=', '.join(self.mapped('name')),
            ))
        over = self.move_ids._stores_over_received()
        if over:
            raise ValidationError(over._stores_over_received_message())
        self._stores_name_receipt_batches()
        result = super().button_validate()
        for picking in self.filtered(lambda p: p.state == 'done'):
            picking._stores_post_rejections()
        return result

    def _stores_name_receipt_batches(self):
        """New batches of a receipt: a batch without a number takes the
        receipt's number, and expires on the line's Expiry Date (typed by
        the Store Keeper, or receipt date + shelf life)."""
        undated = self.filtered(lambda p: p.picking_type_code == 'incoming').move_ids.filtered(
            lambda m: m.use_expiration_date and not m.stores_expiry_date
            and not m.product_uom.is_zero(m.quantity))
        if undated:
            raise UserError(_(
                'Enter the expiry date of: %s.', ', '.join(undated.product_id.mapped('display_name'))))
        for picking in self.filtered(lambda p: p.picking_type_code == 'incoming'):
            for line in picking.move_line_ids.filtered(
                lambda l: l.product_id.tracking == 'lot' and not l.lot_id
                and not l.product_uom_id.is_zero(l.quantity)
            ):
                if not line.lot_name:
                    line.lot_name = picking.name
                move = line.move_id
                expiry = move.stores_expiry_date
                if not (expiry and line.product_id.use_expiration_date):
                    continue
                # A date typed in the line's details (one product in two
                # batches) is kept; otherwise the line's Expiry Date applies.
                proposed = (picking.scheduled_date or fields.Datetime.now()) + timedelta(
                    days=line.product_id.expiration_time)
                if not line.expiration_date or abs(line.expiration_date - proposed) < timedelta(minutes=1):
                    line.expiration_date = move._stores_end_of_day(expiry)

    def _stores_post_rejections(self):
        self.ensure_one()
        rejected = self.move_ids.filtered(
            lambda m: not m.product_uom.is_zero(m.stores_rejected_qty)
        )
        if not rejected:
            return
        details = Markup('<br/>').join(
            '%s: %s %s - %s' % (
                move.product_id.display_name,
                move.stores_rejected_qty,
                move.product_uom.name,
                move.stores_reject_reason or self.env._('no reason given'),
            )
            for move in rejected
        )
        body = Markup(_(
            'Rejected at receipt and not taken into stock:<br/>%(details)s'
        )) % {'details': details}
        self.message_post(body=body)
        for order in rejected.purchase_line_id.order_id:
            order.message_post(body=Markup(_('%(receipt)s: ')) % {
                'receipt': self._get_html_link(),
            } + body)


class StockMove(models.Model):
    _inherit = 'stock.move'

    stores_requisition_line_id = fields.Many2one(
        comodel_name='stores.requisition.line', string='Requisition Line',
        copy=False, readonly=True, index='btree_not_null', ondelete='set null',
    )
    stores_rejected_qty = fields.Float(
        string='Rejected Qty', digits='Product Unit', copy=False,
        help='Quantity refused at receipt on quality or damage. It is never '
             'taken into stock and stays pending on the Purchase Order.',
    )
    stores_reject_reason = fields.Char(string='Rejection Reason', copy=False)
    stores_expiry_date = fields.Date(
        string='Expiry Date', compute='_compute_stores_expiry_date', store=True,
        readonly=False, copy=False,
        help='When the received batch expires: receipt date + the item\'s '
             'shelf life, or the date on the pack typed here.',
    )

    @api.depends('product_id', 'picking_id.scheduled_date', 'picking_id.picking_type_id.code')
    def _compute_stores_expiry_date(self):
        for move in self:
            product = move.product_id
            if move.stores_expiry_date or move.picking_code != 'incoming' or not product.use_expiration_date:
                continue
            received = move.picking_id.scheduled_date or fields.Datetime.now()
            move.stores_expiry_date = fields.Date.context_today(move, received) + timedelta(days=product.expiration_time)

    def _stores_end_of_day(self, day):
        """``day`` 23:59:59 local time, as stored (UTC): the batch can be
        used through its expiry date."""
        local = datetime.combine(day, time(23, 59, 59))
        return self.env.tz.localize(local).astimezone(timezone.utc).replace(tzinfo=None)

    def _stores_is_purchase_receipt(self):
        self.ensure_one()
        return self.picking_code == 'incoming' and bool(self.purchase_line_id)

    def _stores_over_received(self):
        """Receipt lines taking in more than was purchased.

        Purchase receipts only: an issue to a department is routinely
        partial, and an adjustment or a scrap has no demand to measure.
        """
        return self.filtered(
            lambda move: move.state not in ('cancel', 'done')
            and move._stores_is_purchase_receipt()
            and move.product_uom.compare(
                move.quantity + move.stores_rejected_qty, move.product_uom_qty,
            ) > 0
        )

    def _stores_over_received_message(self):
        lines = '\n'.join(
            self.env._('%(product)s: %(received)s accepted + %(rejected)s rejected '
              'against %(ordered)s ordered.',
              product=move.product_id.display_name,
              received=move.quantity,
              rejected=move.stores_rejected_qty,
              ordered=move.product_uom_qty)
            for move in self
        )
        return _(
            'Received quantity cannot be more than the purchased quantity.'
            '\n\n%(lines)s\n\n'
            'Receive what actually arrived. The balance of a short receipt '
            'goes on a backorder or stays on the Purchase Order; anything extra has to be ordered '
            'before it can be taken in.',
            lines=lines,
        )

    @api.constrains('stores_rejected_qty')
    def _check_stores_rejected_qty(self):
        for move in self:
            if move.stores_rejected_qty < 0:
                raise ValidationError(_('The Rejected Qty cannot be negative.'))
            over = move._stores_over_received()
            if over:
                raise ValidationError(over._stores_over_received_message())

    @api.onchange('stores_rejected_qty')
    def _onchange_stores_rejected_qty(self):
        """Rejecting part of a line takes it off the accepted quantity."""
        if not self._stores_is_purchase_receipt():
            return
        room = self.product_uom_qty - self.stores_rejected_qty
        if self.product_uom.compare(self.quantity, room) > 0:
            self.quantity = max(room, 0.0)

    @api.onchange('quantity')
    def _onchange_stores_quantity(self):
        """Say so at the keyboard, not only when the receipt is validated."""
        if self._stores_over_received():
            return {'warning': {
                'title': _('Received quantity is too high'),
                'message': self._stores_over_received_message(),
            }}
