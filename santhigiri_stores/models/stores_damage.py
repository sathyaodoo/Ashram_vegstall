# -*- coding: utf-8 -*-
"""Damage Report: damaged stock found in a Stores location, assessed by the
store team and, once approved, returned to the vendor, sent to production
(Kitchen / Bakery) or scrapped - with the cost impact of each.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .fy_sequence import next_number

DAMAGE_STATES = [
    ('draft', 'Reported'),
    ('to_approve', 'Waiting Approval'),
    ('done', 'Done'),
    ('rejected', 'Rejected'),
    ('cancel', 'Cancelled'),
]

DAMAGE_REASONS = [
    ('broken', 'Broken / Leaking'),
    ('handling', 'Handling Damage'),
    ('transit', 'Damaged in Transit'),
    ('spoiled', 'Spoiled'),
    ('expired', 'Expired'),
    ('ageing', 'Unsold Ageing Stock'),
    ('other', 'Other'),
]

DISPOSITIONS = [
    ('vendor', 'Return to Vendor'),
    ('production', 'Send to Production'),
    ('scrap', 'Scrap'),
]


class StoresDamage(models.Model):
    _name = 'stores.damage'
    _description = 'Damage Report'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default=lambda self: _('New'))
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    location_id = fields.Many2one(
        'stock.location', string='Found In', required=True, check_company=True, tracking=True,
        domain="[('is_stores_location', '=', True), ('company_id', 'in', [company_id, False])]",
    )
    state = fields.Selection(DAMAGE_STATES, default='draft', required=True, copy=False, tracking=True)
    reported_by_id = fields.Many2one('res.users', string='Reported By', default=lambda self: self.env.user, readonly=True)
    assessed_by_id = fields.Many2one('res.users', string='Assessed By', readonly=True, copy=False)
    approved_by_id = fields.Many2one('res.users', string='Approved By', readonly=True, copy=False)
    reject_reason = fields.Char(string='Rejection Reason', readonly=True, copy=False, tracking=True)
    notes = fields.Text()
    line_ids = fields.One2many('stores.damage.line', 'damage_id', string='Damaged Items', copy=True)
    picking_ids = fields.Many2many('stock.picking', string='Transfers', readonly=True, copy=False)
    scrap_ids = fields.Many2many('stock.scrap', string='Scrap Orders', readonly=True, copy=False)
    currency_id = fields.Many2one(related='company_id.currency_id')
    loss_value = fields.Monetary(string='Loss (Scrapped)', compute='_compute_values', store=True)
    vendor_value = fields.Monetary(string='To Recover from Vendors', compute='_compute_values', store=True)
    production_value = fields.Monetary(string='Sent to Production', compute='_compute_values', store=True)

    @api.depends('line_ids.value', 'line_ids.disposition')
    def _compute_values(self):
        for damage in self:
            values = {key: 0.0 for key, _label in DISPOSITIONS}
            for line in damage.line_ids:
                if line.disposition:
                    values[line.disposition] += line.value
            damage.loss_value = values['scrap']
            damage.vendor_value = values['vendor']
            damage.production_value = values['production']

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['name'] = next_number(self.with_company(company), 'stores.damage', 'DMG', vals.get('date')) or _('New')
        return super().create(vals_list)

    def unlink(self):
        if self.filtered(lambda d: d.state == 'done'):
            raise UserError(_('A completed Damage Report cannot be deleted.'))
        return super().unlink()

    # ------------------------------------------------------------------
    # Steps
    # ------------------------------------------------------------------

    def _check_group(self, xmlid, step):
        if not self.env.user.has_group(xmlid):
            raise UserError(_('Only a %(role)s can %(step)s a Damage Report.',
                              role=self.env.ref(xmlid).name, step=step))

    def action_submit(self):
        """The store team has decided where each item goes."""
        self._check_group('santhigiri_stores.group_stores_keeper', _('assess'))
        for damage in self:
            if damage.state != 'draft':
                raise UserError(_('%s is not waiting for assessment.', damage.name))
            if not damage.line_ids:
                raise UserError(_('Add the damaged items first.'))
            damage.line_ids._check_ready()
            damage.write({'state': 'to_approve', 'assessed_by_id': self.env.uid})
        return True

    def _can_approve(self):
        self.ensure_one()
        return self.env.user.has_group('santhigiri_stores.group_stores_manager')

    def action_approve(self):
        """Approved: stock leaves for the vendor, the kitchen or the scrap."""
        for damage in self:
            if not damage._can_approve():
                raise UserError(_('Only a Stores Manager can approve %s.', damage.name))
            if damage.state != 'to_approve':
                raise UserError(_('%s is not waiting for approval.', damage.name))
            damage.line_ids._check_ready()
            damage.line_ids._freeze_cost()
            damage._execute()
            damage.write({'state': 'done', 'approved_by_id': self.env.uid})
        return True

    def action_reject(self, reason=None):
        for damage in self:
            if not damage._can_approve():
                raise UserError(_('Only a Stores Manager can reject %s.', damage.name))
            damage.write({'state': 'rejected', 'reject_reason': reason or _('Rejected')})
        return True

    def action_open_reject(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Reject %s', self.name),
            'res_model': 'stores.damage.reject', 'view_mode': 'form', 'target': 'new',
            'context': {'default_damage_id': self.id},
        }

    def action_reset_draft(self):
        self.filtered(lambda d: d.state in ('to_approve', 'rejected')).write({'state': 'draft', 'reject_reason': False})
        return True

    def action_cancel(self):
        if self.filtered(lambda d: d.state == 'done'):
            raise UserError(_('A completed Damage Report cannot be cancelled.'))
        self.write({'state': 'cancel'})
        return True

    # ------------------------------------------------------------------
    # Stock
    # ------------------------------------------------------------------

    def _execute(self):
        self.ensure_one()
        lines = self.line_ids
        scraps = lines.filtered(lambda l: l.disposition == 'scrap')._do_scrap()
        pickings = self.env['stock.picking']
        for vendor in lines.filtered(lambda l: l.disposition == 'vendor').vendor_id:
            pickings |= self._move_out(
                lines.filtered(lambda l: l.disposition == 'vendor' and l.vendor_id == vendor),
                self.env.ref('stock.stock_location_suppliers'), 'out', vendor)
        for dest in lines.filtered(lambda l: l.disposition == 'production').production_location_id:
            pickings |= self._move_out(
                lines.filtered(lambda l: l.disposition == 'production' and l.production_location_id == dest),
                dest, 'internal')
        self.write({'scrap_ids': [(6, 0, scraps.ids)], 'picking_ids': [(6, 0, pickings.ids)]})

    def _move_out(self, lines, dest, kind, partner=None):
        """One validated transfer for ``lines``, each from its own batch."""
        warehouse = self.location_id.warehouse_id or self.env['stock.warehouse'].search(
            [('company_id', '=', self.company_id.id)], limit=1)
        picking_type = warehouse.out_type_id if kind == 'out' else warehouse.int_type_id
        Picking = self.env['stock.picking'].sudo().with_company(self.company_id)
        picking = Picking.create({
            'picking_type_id': picking_type.id,
            'location_id': self.location_id.id,
            'location_dest_id': dest.id,
            'partner_id': partner.id if partner else False,
            'origin': self.name,
            'company_id': self.company_id.id,
            'move_ids': [fields.Command.create({
                'product_id': line.product_id.id,
                'product_uom': line.uom_id.id,
                'product_uom_qty': line.quantity,
                'location_id': self.location_id.id,
                'location_dest_id': dest.id,
            }) for line in lines],
        })
        picking.action_confirm()
        # The damaged batch itself, whatever confirming reserved.
        for move, line in zip(picking.move_ids, lines):
            move.move_line_ids.unlink()
            self.env['stock.move.line'].sudo().create({
                'move_id': move.id, 'picking_id': picking.id,
                'product_id': line.product_id.id, 'product_uom_id': line.uom_id.id,
                'quantity': line.quantity, 'lot_id': line.lot_id.id,
                'location_id': self.location_id.id, 'location_dest_id': dest.id,
            })
        picking.move_ids.picked = True
        # skip_expired: expired stock going back or to the kitchen is intended.
        picking.with_context(skip_backorder=True, skip_expired=True, skip_sms=True).button_validate()
        if picking.state != 'done':
            raise UserError(_('The transfer for %s could not be completed.', self.name))
        return picking


class StoresDamageLine(models.Model):
    _name = 'stores.damage.line'
    _description = 'Damage Report Line'
    _order = 'damage_id, id'

    damage_id = fields.Many2one('stores.damage', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='damage_id.company_id', store=True)
    location_id = fields.Many2one(related='damage_id.location_id', store=True, string='Found In')
    date = fields.Date(related='damage_id.date', store=True)
    state = fields.Selection(related='damage_id.state', store=True)
    product_id = fields.Many2one('product.product', string='Item', required=True,
                                 domain="[('is_storable', '=', True)]")
    tracking = fields.Selection(related='product_id.tracking')
    lot_id = fields.Many2one(
        'stock.lot', string='Batch',
        domain="[('product_id', '=', product_id), ('company_id', 'in', [company_id, False])]",
    )
    expiration_date = fields.Datetime(related='lot_id.expiration_date', string='Expiry')
    quantity = fields.Float(digits='Product Unit', required=True, default=1.0)
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    reason = fields.Selection(DAMAGE_REASONS, required=True, default='broken')
    disposition = fields.Selection(DISPOSITIONS, string='Route',
                                   help='Decided by the store team when assessing.')
    vendor_id = fields.Many2one(
        'res.partner', string='Vendor', compute='_compute_vendor_id', store=True, readonly=False,
        help='Who supplied the batch: its receipt, else the item\'s first vendor.',
    )
    production_location_id = fields.Many2one(
        'stock.location', string='Send To', compute='_compute_production_location_id', store=True,
        readonly=False, domain="[('is_stores_location', '=', True), ('company_id', 'in', [company_id, False])]",
        help='The department that can still use it (Kitchen, Bakery).',
    )
    unit_cost = fields.Float(digits='Product Price', compute='_compute_unit_cost', store=True, readonly=False)
    currency_id = fields.Many2one(related='company_id.currency_id')
    value = fields.Monetary(compute='_compute_value', store=True)
    note = fields.Char()

    @api.depends('lot_id', 'product_id', 'disposition')
    def _compute_vendor_id(self):
        for line in self:
            if line.disposition != 'vendor' or line.vendor_id:
                continue
            receipt = self.env['stock.move.line'].sudo().search([
                ('lot_id', '=', line.lot_id.id), ('state', '=', 'done'),
                ('location_id.usage', '=', 'supplier'),
            ], order='date', limit=1) if line.lot_id else self.env['stock.move.line']
            line.vendor_id = receipt.picking_id.partner_id or line.product_id.seller_ids[:1].partner_id

    @api.depends('disposition', 'company_id')
    def _compute_production_location_id(self):
        for line in self:
            if line.disposition != 'production' or line.production_location_id:
                continue
            line.production_location_id = self.env['stock.location'].search([
                ('is_stores_location', '=', True), ('dept_code', 'in', ('KIT', 'BAK')),
                ('company_id', '=', (line.company_id or self.env.company).id),
            ], order='dept_code desc', limit=1)

    @api.depends('product_id', 'company_id')
    def _compute_unit_cost(self):
        for line in self:
            line.unit_cost = line.product_id.with_company(line.company_id or self.env.company).standard_price

    @api.depends('quantity', 'unit_cost')
    def _compute_value(self):
        for line in self:
            line.value = line.quantity * line.unit_cost

    def _freeze_cost(self):
        """The cost at approval is the one booked."""
        for line in self:
            line.unit_cost = line.product_id.with_company(line.company_id).standard_price

    def _check_ready(self):
        problems = []
        for line in self:
            name = line.product_id.display_name
            if line.uom_id.compare(line.quantity, 0) <= 0:
                problems.append(_('%s: enter the damaged quantity', name))
            if line.product_id.tracking != 'none' and not line.lot_id:
                problems.append(_('%s: choose the batch', name))
            if not line.disposition:
                problems.append(_('%s: choose the route (vendor, production or scrap)', name))
            elif line.disposition == 'vendor' and not line.vendor_id:
                problems.append(_('%s: choose the vendor', name))
            elif line.disposition == 'production' and not line.production_location_id:
                problems.append(_('%s: choose where it goes', name))
            available = line.product_id.with_context(
                location=line.location_id.id, lot_id=line.lot_id.id or None).qty_available
            if line.product_id.uom_id.compare(available, line.quantity) < 0:
                problems.append(_('%(item)s: only %(qty)s %(uom)s in %(where)s',
                                  item=name, qty=available, uom=line.uom_id.name,
                                  where=line.location_id.display_name))
        if problems:
            raise UserError('\n'.join(problems))

    def _do_scrap(self):
        Scrap = self.env['stock.scrap'].sudo()
        Tag = self.env['stock.scrap.reason.tag'].sudo()
        reasons = dict(DAMAGE_REASONS)
        scraps = Scrap
        for line in self:
            label = reasons[line.reason]
            tag = Tag.search([('name', '=', label)], limit=1) or Tag.create({'name': label})
            scrap = Scrap.with_company(line.company_id).create({
                'product_id': line.product_id.id,
                'product_uom_id': line.uom_id.id,
                'scrap_qty': line.quantity,
                'lot_id': line.lot_id.id,
                'location_id': line.location_id.id,
                'origin': line.damage_id.name,
                'company_id': line.company_id.id,
                'scrap_reason_tag_ids': [(6, 0, tag.ids)],
            })
            scrap.do_scrap()
            scraps |= scrap
        return scraps


class StoresDamageReject(models.TransientModel):
    _name = 'stores.damage.reject'
    _description = 'Reject Damage Report'

    damage_id = fields.Many2one('stores.damage', required=True)
    reason = fields.Char(required=True)

    def action_reject(self):
        self.damage_id.action_reject(self.reason)
        return {'type': 'ir.actions.act_window_close'}
