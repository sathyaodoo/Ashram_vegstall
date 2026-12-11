# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class StoresGrnWizard(models.TransientModel):
    _name = 'stores.grn.wizard'
    _description = 'Create GRN'

    order_id = fields.Many2one('purchase.order', string='Purchase Order', required=True, readonly=True)
    partner_id = fields.Many2one(related='order_id.partner_id', string='Vendor')
    line_ids = fields.One2many('stores.grn.wizard.line', 'wizard_id', string='Items')

    def action_confirm(self):
        self.ensure_one()
        picking = self.order_id._stores_create_grn(
            {line.purchase_line_id: line.quantity for line in self.line_ids})
        return {
            'type': 'ir.actions.act_window', 'name': _('GRN'), 'res_model': 'stock.picking',
            'res_id': picking.id, 'view_mode': 'form', 'target': 'current',
        }


class StoresGrnWizardLine(models.TransientModel):
    _name = 'stores.grn.wizard.line'
    _description = 'Create GRN: Item'

    wizard_id = fields.Many2one('stores.grn.wizard', required=True, ondelete='cascade')
    purchase_line_id = fields.Many2one('purchase.order.line', required=True, readonly=True)
    product_id = fields.Many2one(related='purchase_line_id.product_id', string='Product')
    uom_id = fields.Many2one(related='purchase_line_id.product_uom_id', string='Unit')
    demand = fields.Float(related='purchase_line_id.product_qty', string='Demand')
    received_qty = fields.Float(related='purchase_line_id.qty_received', string='Received')
    pending_qty = fields.Float(string='Pending', compute='_compute_pending_qty', digits='Product Unit',
                               help='Still to receive: ordered, less received, less open GRNs.')
    quantity = fields.Float(string='Quantity', digits='Product Unit', help='Quantity arrived now.')

    @api.depends('purchase_line_id')
    def _compute_pending_qty(self):
        for line in self:
            line.pending_qty = line.purchase_line_id._stores_grn_pending_qty()
