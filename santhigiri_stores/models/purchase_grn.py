# -*- coding: utf-8 -*-
"""Goods Received Notes: receipts are made from the Purchase Order on demand.

Odoo creates the receipt the moment an order is confirmed (and again when a
line's quantity changes). Here nothing is created then: the Store Keeper
presses Create GRN when the goods arrive, enters what came, and gets a
receipt (GRN) for exactly that. What is not received stays pending on the
order for the next GRN; no backorder is made.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

#: Context key: a GRN is being made, the receipt is wanted.
GRN_CTX = 'stores_grn'


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    stores_grn_pending = fields.Boolean(
        string='Goods Pending', compute='_compute_stores_grn_pending',
        help='Ordered goods not yet received nor on an open GRN.')

    @api.depends('state', 'order_line.product_qty', 'order_line.qty_received', 'order_line.move_ids.state',
                 'order_line.move_ids.product_uom_qty')
    def _compute_stores_grn_pending(self):
        for order in self:
            order.stores_grn_pending = order.state == 'purchase' and any(
                not line.product_uom_id.is_zero(line._stores_grn_pending_qty())
                for line in order.order_line._stores_grn_lines())

    def _create_picking(self):
        # No receipt at confirmation: Create GRN makes it when goods arrive.
        if not self.env.context.get(GRN_CTX):
            return True
        return super()._create_picking()

    def action_stores_create_grn(self):
        self.ensure_one()
        if self.state != 'purchase':
            raise UserError(_('Confirm the Purchase Order before receiving goods.'))
        lines = self.order_line._stores_grn_lines().filtered(
            lambda l: not l.product_uom_id.is_zero(l._stores_grn_pending_qty()))
        if not lines:
            raise UserError(_('Everything on %s is received or on an open GRN.', self.name))
        wizard = self.env['stores.grn.wizard'].create({
            'order_id': self.id,
            'line_ids': [fields.Command.create({
                'purchase_line_id': line.id,
                'quantity': line._stores_grn_pending_qty(),
            }) for line in lines],
        })
        return {
            'type': 'ir.actions.act_window', 'name': _('Create GRN'), 'res_model': 'stores.grn.wizard',
            'res_id': wizard.id, 'view_mode': 'form', 'target': 'new',
        }

    def _stores_create_grn(self, quantities=None):
        """A receipt for ``quantities`` ({purchase line: qty in its unit};
        default: everything pending). Returns the receipt, ready to validate."""
        self.ensure_one()
        order = self.with_company(self.company_id)
        if quantities is None:
            quantities = {line: line._stores_grn_pending_qty() for line in order.order_line._stores_grn_lines()}
        quantities = {line: qty for line, qty in quantities.items() if not line.product_uom_id.is_zero(qty)}
        if not quantities:
            raise UserError(_('Enter the quantity received.'))
        for line, qty in quantities.items():
            if qty < 0:
                raise UserError(_('The quantity of %s cannot be negative.', line.product_id.display_name))
            pending = line._stores_grn_pending_qty()
            if line.product_uom_id.compare(qty, pending) > 0:
                raise UserError(_(
                    '%(item)s: %(qty)s %(uom)s is more than the %(pending)s %(uom)s still to receive.',
                    item=line.product_id.display_name, qty=qty, pending=pending, uom=line.product_uom_id.name))
        picking = self.env['stock.picking'].with_context(**{GRN_CTX: True}).sudo().create(order._prepare_picking())
        moves = self.env['stock.move']
        for line, qty in quantities.items():
            product_qty, product_uom = line.product_uom_id._adjust_uom_quantities(qty, line.product_id.uom_id)
            vals = line._prepare_stock_move_vals(picking, line._get_stock_move_price_unit(), product_qty, product_uom)
            vals['move_dest_ids'] = False
            moves |= self.env['stock.move'].sudo().create(vals)
        moves = moves._action_confirm()
        moves._action_assign()
        # The quantities typed are the quantities received: ready to validate.
        for move in moves:
            move.quantity = move.product_uom_qty
        picking.action_confirm()
        picking.message_post_with_source(
            'mail.message_origin_link', render_values={'self': picking, 'origin': order},
            subtype_xmlid='mail.mt_note')
        order.message_post(body=_('GRN %s created.', picking._get_html_link()))
        return picking.with_env(self.env)


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    def _create_or_update_picking(self):
        # A changed quantity stays pending on the order for the next GRN.
        if not self.env.context.get(GRN_CTX):
            return
        return super()._create_or_update_picking()

    @api.depends('move_ids.state', 'move_ids.quantity', 'move_ids.product_uom')
    def _compute_qty_invoiced(self):
        """Billable as soon as it is on a GRN, before the GRN is validated:
        the received quantity plus what open GRNs hold (their accepted qty)."""
        super()._compute_qty_invoiced()
        for line in self:
            if line.order_id.state != 'purchase' or line.product_id.purchase_method == 'purchase' \
                    or line.product_id.type != 'consu':
                continue
            line.qty_to_invoice += line._stores_grn_open_qty('quantity')

    def _stores_grn_open_qty(self, field='product_uom_qty'):
        """On GRNs not yet validated, in the line's unit."""
        self.ensure_one()
        return sum(
            move.product_uom._compute_quantity(move[field], self.product_uom_id, rounding_method='HALF-UP')
            for move in self.move_ids.filtered(
                lambda m: m.state not in ('done', 'cancel') and m.location_dest_id.usage != 'supplier'
                and m.picking_code == 'incoming'))

    def _stores_grn_lines(self):
        """Lines that are received into stock."""
        return self.filtered(lambda l: not l.display_type and l.product_id.type == 'consu')

    def _stores_grn_pending_qty(self):
        """Ordered, less received, less what is on open GRNs (line's unit)."""
        self.ensure_one()
        return max(self.product_qty - self.qty_received - self._stores_grn_open_qty(), 0.0)


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def button_validate(self):
        # A short GRN leaves the balance on the order, not on a backorder.
        grns = self.filtered(lambda p: p.picking_type_code == 'incoming' and p.purchase_id)
        if grns:
            ids = set(self.env.context.get('picking_ids_not_to_backorder') or []) | set(grns.ids)
            self = self.with_context(skip_backorder=True, picking_ids_not_to_backorder=list(ids))
        return super().button_validate()
