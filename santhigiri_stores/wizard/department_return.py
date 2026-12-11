# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class StoresDepartmentReturn(models.TransientModel):
    """Send unused material from a department back to the Main Store.

    Recorded as a validated internal transfer on the Department Return
    operation type, so the Stock Register shows it against both locations.
    """
    _name = 'stores.department.return'
    _description = 'Department Return'

    department_id = fields.Many2one(
        comodel_name='stock.location', string='Department', required=True,
        domain="[('is_stores_location', '=', True), ('is_main_store', '=', False)]",
    )
    location_dest_id = fields.Many2one(
        comodel_name='stock.location', string='Return To', required=True,
        default=lambda self: self.env['stock.location']._get_main_store(
            raise_if_not_found=False,
        ),
        domain="[('is_stores_location', '=', True)]",
    )
    reason = fields.Char(string='Reason', required=True)
    company_id = fields.Many2one(
        comodel_name='res.company', required=True,
        default=lambda self: self.env.company,
    )
    line_ids = fields.One2many(
        comodel_name='stores.department.return.line', inverse_name='wizard_id',
        string='Lines',
    )

    def action_return(self):
        self.ensure_one()
        lines = self.line_ids.filtered(lambda line: line.product_qty > 0)
        if not lines:
            raise UserError(_('Add at least one item to return.'))
        if self.department_id == self.location_dest_id:
            raise UserError(_('The department and the store must be different.'))
        short = lines.filtered(
            lambda line: line.product_uom_id.compare(line.product_qty, line.available_qty) > 0
        )
        if short:
            raise UserError(_(
                '%(dept)s does not hold that much of: %(items)s.',
                dept=self.department_id.display_name,
                items=', '.join(short.product_id.mapped('display_name')),
            ))
        picking_type = self.env['stock.picking.type']._stores_get_type(
            'return', self.company_id,
        )
        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'origin': _('Return from %s', self.department_id.display_name),
            'location_id': self.department_id.id,
            'location_dest_id': self.location_dest_id.id,
            'company_id': self.company_id.id,
            'stores_return_reason': self.reason,
            'move_ids': [
                fields.Command.create({
                    'product_id': line.product_id.id,
                    'product_uom': line.product_uom_id.id,
                    'product_uom_qty': line.product_qty,
                    'location_id': self.department_id.id,
                    'location_dest_id': self.location_dest_id.id,
                })
                for line in lines
            ],
        })
        picking.action_confirm()
        picking.action_assign()
        # Batches go back as they are, with their expiry dates; expired ones
        # too, so they can be written off or returned to the vendor.
        picking.move_ids._stores_take_batches()
        for move in picking.move_ids:
            if move.has_tracking == 'none':
                move.quantity = move.product_uom_qty
            move.picked = True
        # skip_expired: expired batches coming back is the point, not a mistake.
        picking.with_context(skip_backorder=True, skip_expired=True).button_validate()
        picking.message_post(body=_('Returned. Reason: %(reason)s', reason=self.reason))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Department Return'),
            'res_model': 'stock.picking',
            'view_mode': 'form',
            'res_id': picking.id,
        }


class StoresDepartmentReturnLine(models.TransientModel):
    _name = 'stores.department.return.line'
    _description = 'Department Return Line'

    wizard_id = fields.Many2one(
        comodel_name='stores.department.return', required=True,
        ondelete='cascade',
    )
    product_id = fields.Many2one(
        comodel_name='product.product', string='Item', required=True,
        domain="[('is_storable', '=', True)]",
    )
    allowed_uom_ids = fields.Many2many(
        comodel_name='uom.uom', compute='_compute_allowed_uom_ids',
    )
    product_uom_id = fields.Many2one(
        comodel_name='uom.uom', string='Unit', required=True,
        compute='_compute_product_uom_id', store=True, readonly=False,
        precompute=True, domain="[('id', 'in', allowed_uom_ids)]",
    )
    product_qty = fields.Float(
        string='Quantity', digits='Product Unit', required=True, default=1.0,
    )
    available_qty = fields.Float(
        string='In Department', digits='Product Unit',
        compute='_compute_available_qty',
    )

    @api.depends('product_id')
    def _compute_allowed_uom_ids(self):
        for line in self:
            line.allowed_uom_ids = line.product_id.uom_id | line.product_id.uom_ids

    @api.depends('product_id')
    def _compute_product_uom_id(self):
        for line in self:
            if line.product_id and line.product_uom_id not in line.allowed_uom_ids:
                line.product_uom_id = line.product_id.uom_id

    @api.depends('product_id', 'product_uom_id', 'wizard_id.department_id')
    def _compute_available_qty(self):
        for line in self:
            department = line.wizard_id.department_id
            if not line.product_id or not department:
                line.available_qty = 0.0
                continue
            qty = line.product_id.with_context(location=department.id).qty_available
            line.available_qty = line.product_id.uom_id._compute_quantity(
                qty, line.product_uom_id or line.product_id.uom_id,
            )

    @api.constrains('product_qty')
    def _check_product_qty(self):
        for line in self:
            if line.product_qty < 0:
                raise ValidationError(_('A returned quantity cannot be negative.'))
