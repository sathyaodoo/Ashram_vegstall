# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class BakerySendSupermarket(models.TransientModel):
    """Finished bakery items from the Bakery to the Supermarket shelves, as
    one validated transfer: oldest batch first, expired ones stay behind."""
    _name = 'bakery.send.supermarket'
    _description = 'Send to Supermarket'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    line_ids = fields.One2many('bakery.send.supermarket.line', 'wizard_id', string='Items')

    @api.model
    def default_get(self, fields_list):
        result = super().default_get(fields_list)
        company = self.env.company
        bakery = company._bakery_department(raise_if_missing=True)
        lines = []
        for product in self.env['product.product'].search([('kitchen_item_type', '=', 'bakery')]):
            usable = product._stores_usable_qty(bakery)
            if product.uom_id.compare(usable, 0) > 0:
                lines.append((0, 0, {'product_id': product.id, 'available_qty': usable, 'quantity': usable}))
        result['line_ids'] = lines
        return result

    def action_send(self):
        self.ensure_one()
        lines = self.line_ids.filtered(lambda l: l.product_id.uom_id.compare(l.quantity, 0) > 0)
        if not lines:
            raise UserError(_('Nothing to send: every quantity is zero.'))
        company = self.company_id
        bakery = company._bakery_department(raise_if_missing=True)
        warehouse = company._supermarket_require()
        shelf = warehouse.lot_stock_id
        picking = self.env['stock.picking'].sudo().with_company(company).create({
            'picking_type_id': warehouse.int_type_id.id,
            'location_id': bakery.id,
            'location_dest_id': shelf.id,
            'origin': _('Bakery'),
            'company_id': company.id,
            'move_ids': [fields.Command.create({
                'product_id': line.product_id.id,
                'product_uom': line.product_id.uom_id.id,
                'product_uom_qty': line.quantity,
                'location_id': bakery.id,
                'location_dest_id': shelf.id,
            }) for line in lines],
        })
        picking.action_confirm()
        picking.action_assign()
        short = picking.move_ids._stores_short_of_unexpired()
        untracked_short = picking.move_ids.filtered(
            lambda m: m.has_tracking == 'none' and m.product_uom.compare(
                m.product_id._stores_usable_qty(bakery), m.product_uom_qty) < 0)
        if short or untracked_short:
            raise UserError(_('Not enough in the Bakery:\n%s', '\n'.join(
                short + untracked_short.product_id.mapped('display_name'))))
        for move in picking.move_ids:
            if move.has_tracking == 'none':
                move.quantity = move.product_uom_qty
            move.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        return {
            'type': 'ir.actions.act_window', 'name': _('Sent to Supermarket'),
            'res_model': 'stock.picking', 'res_id': picking.id, 'view_mode': 'form',
        }


class BakerySendSupermarketLine(models.TransientModel):
    _name = 'bakery.send.supermarket.line'
    _description = 'Send to Supermarket Line'

    wizard_id = fields.Many2one('bakery.send.supermarket', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Item', required=True,
                                 domain="[('kitchen_item_type', '=', 'bakery')]")
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    available_qty = fields.Float(string='In Bakery (unexpired)', digits='Product Unit', readonly=True)
    quantity = fields.Float(string='Send', digits='Product Unit')
