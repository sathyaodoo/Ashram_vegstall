# -*- coding: utf-8 -*-
"""Weight Loss: loose produce (carrot, onion, banana...) dries out and weighs
less a few days after it was received. The store reweighs the batches it
holds, the difference against the system is written off as weight loss, and
the loss is compared with the normal loss set on the item: anything above
that waits for the Stores Manager.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .fy_sequence import next_number

WEIGHT_LOSS_STATES = [
    ('draft', 'Weighing'),
    ('to_approve', 'Waiting Approval'),
    ('done', 'Done'),
    ('rejected', 'Rejected'),
    ('cancel', 'Cancelled'),
]

WEIGHT_LOSS_TAG = 'Weight Loss (drying)'


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    weight_loss_track = fields.Boolean(
        string='Loses Weight in Storage',
        help='Loose items that dry out (vegetables, fruit): they are listed when the store reweighs its stock.')
    weight_loss_allowed = fields.Float(
        string='Normal Weight Loss %', digits=(5, 2),
        help='The loss accepted without approval, from receipt to reweighing. '
             'A bigger loss waits for the Stores Manager.')


class StoresWeightLoss(models.Model):
    _name = 'stores.weight.loss'
    _description = 'Weight Loss'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default=lambda self: _('New'))
    date = fields.Date(string='Weighed On', required=True, default=fields.Date.context_today, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    location_id = fields.Many2one(
        'stock.location', string='Location', required=True, check_company=True, tracking=True,
        domain="[('is_stores_location', '=', True), ('company_id', 'in', [company_id, False])]",
    )
    state = fields.Selection(WEIGHT_LOSS_STATES, default='draft', required=True, copy=False, tracking=True)
    weighed_by_id = fields.Many2one('res.users', string='Weighed By', default=lambda self: self.env.user, readonly=True)
    approved_by_id = fields.Many2one('res.users', string='Approved By', readonly=True, copy=False)
    reject_reason = fields.Char(string='Rejection Reason', readonly=True, copy=False, tracking=True)
    notes = fields.Text()
    line_ids = fields.One2many('stores.weight.loss.line', 'weight_loss_id', string='Items', copy=False)
    scrap_ids = fields.Many2many('stock.scrap', string='Write-offs', readonly=True, copy=False)
    currency_id = fields.Many2one(related='company_id.currency_id')
    loss_value = fields.Monetary(string='Loss Value', compute='_compute_totals', store=True)
    over_count = fields.Integer(string='Above Normal', compute='_compute_totals', store=True)

    @api.depends('line_ids.value', 'line_ids.over_limit')
    def _compute_totals(self):
        for record in self:
            record.loss_value = sum(record.line_ids.mapped('value'))
            record.over_count = len(record.line_ids.filtered('over_limit'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['name'] = next_number(self.with_company(company), 'stores.weight.loss', 'WTL',
                                           vals.get('date')) or _('New')
        return super().create(vals_list)

    def unlink(self):
        if self.filtered(lambda r: r.state == 'done'):
            raise UserError(_('A completed Weight Loss entry cannot be deleted.'))
        return super().unlink()

    # ------------------------------------------------------------------
    # Weighing sheet
    # ------------------------------------------------------------------

    def action_load(self):
        """List every batch of the items that lose weight held in the
        location; lines already weighed are kept."""
        for record in self:
            if record.state != 'draft':
                raise UserError(_('%s is not being weighed.', record.name))
            quants = self.env['stock.quant'].search([
                ('location_id', 'child_of', record.location_id.id),
                ('company_id', '=', record.company_id.id),
                ('product_id.weight_loss_track', '=', True),
                ('quantity', '>', 0),
            ], order='product_id, in_date')
            have = {(l.product_id.id, l.lot_id.id) for l in record.line_ids}
            new = []
            for quant in quants:
                key = (quant.product_id.id, quant.lot_id.id)
                if key in have:
                    continue
                have.add(key)
                new.append(fields.Command.create({'product_id': quant.product_id.id, 'lot_id': quant.lot_id.id}))
            if not new and not record.line_ids:
                raise UserError(_('No stock of items that lose weight in %s. Tick "Loses Weight in Storage" '
                                  'on the item (Purchase tab) first.', record.location_id.display_name))
            record.line_ids = new
        return True

    # ------------------------------------------------------------------
    # Steps
    # ------------------------------------------------------------------

    def action_confirm(self):
        """Weighing done: within the normal loss it is written off now,
        above it waits for the Stores Manager."""
        if not self.env.user.has_group('santhigiri_stores.group_stores_keeper'):
            raise UserError(_('Only a Store Keeper can confirm a reweighing.'))
        for record in self:
            if record.state != 'draft':
                raise UserError(_('%s is not being weighed.', record.name))
            if not record.line_ids:
                raise UserError(_('Load the items and enter what they weigh now.'))
            record.line_ids._refresh_system_qty()
            record.line_ids._check_ready()
            if record.line_ids.filtered('over_limit') and not record._can_approve():
                record.state = 'to_approve'
                record._notify_managers()
            else:
                record._execute()
        return True

    def _can_approve(self):
        return self.env.user.has_group('santhigiri_stores.group_stores_manager')

    def action_approve(self):
        for record in self:
            if not record._can_approve():
                raise UserError(_('Only a Stores Manager can approve %s.', record.name))
            if record.state != 'to_approve':
                raise UserError(_('%s is not waiting for approval.', record.name))
            record.line_ids._check_ready()
            record._execute()
        return True

    def action_reject(self, reason=None):
        for record in self:
            if not record._can_approve():
                raise UserError(_('Only a Stores Manager can reject %s.', record.name))
            record.write({'state': 'rejected', 'reject_reason': reason or _('Rejected')})
        return True

    def action_open_reject(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Reject %s', self.name),
            'res_model': 'stores.weight.loss.reject', 'view_mode': 'form', 'target': 'new',
            'context': {'default_weight_loss_id': self.id},
        }

    def action_reset_draft(self):
        self.filtered(lambda r: r.state in ('to_approve', 'rejected')).write(
            {'state': 'draft', 'reject_reason': False})
        return True

    def action_cancel(self):
        if self.filtered(lambda r: r.state == 'done'):
            raise UserError(_('A completed Weight Loss entry cannot be cancelled.'))
        self.write({'state': 'cancel'})
        return True

    def action_view_scraps(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('santhigiri_stores.action_stores_wastage')
        action['domain'] = [('id', 'in', self.scrap_ids.ids)]
        action['context'] = {}
        return action

    def _notify_managers(self):
        self.ensure_one()
        managers = self.env.ref('santhigiri_stores.group_stores_manager').user_ids.filtered(
            lambda u: self.company_id in u.company_ids)
        over = self.line_ids.filtered('over_limit')
        body = _('%(count)s item(s) lost more weight than normal: %(items)s. Waiting for approval.',
                 count=len(over),
                 items=', '.join('%s %.1f%% (normal %.1f%%)' % (l.product_id.display_name, l.loss_pct, l.allowed_pct)
                                 for l in over))
        self.message_post(body=body, partner_ids=managers.partner_id.ids, subtype_xmlid='mail.mt_note')

    # ------------------------------------------------------------------
    # Stock
    # ------------------------------------------------------------------

    def _execute(self):
        """Write the lost weight off with the Weight Loss wastage reason, so
        it also shows in the wastage reports."""
        self.ensure_one()
        Tag = self.env['stock.scrap.reason.tag'].sudo()
        tag = Tag.with_context(active_test=False).search([('name', '=', WEIGHT_LOSS_TAG)], limit=1) \
            or Tag.create({'name': WEIGHT_LOSS_TAG})
        Scrap = self.env['stock.scrap'].sudo().with_company(self.company_id)
        scraps = Scrap
        for line in self.line_ids:
            line.unit_cost = line.product_id.with_company(self.company_id).standard_price
            if line.uom_id.compare(line.loss_qty, 0) <= 0:
                continue
            scrap = Scrap.create({
                'product_id': line.product_id.id,
                'product_uom_id': line.uom_id.id,
                'scrap_qty': line.loss_qty,
                'lot_id': line.lot_id.id,
                'location_id': line.quant_location_id.id or self.location_id.id,
                'origin': self.name,
                'company_id': self.company_id.id,
                'scrap_reason_tag_ids': [(6, 0, tag.ids)],
            })
            scrap.with_context(skip_expired=True).do_scrap()
            scraps |= scrap
        self.write({'state': 'done', 'approved_by_id': self.env.uid, 'scrap_ids': [(6, 0, scraps.ids)]})


class StoresWeightLossLine(models.Model):
    _name = 'stores.weight.loss.line'
    _description = 'Weight Loss Line'
    _order = 'weight_loss_id, product_id, received_on, id'

    weight_loss_id = fields.Many2one('stores.weight.loss', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='weight_loss_id.company_id', store=True)
    location_id = fields.Many2one(related='weight_loss_id.location_id', store=True)
    date = fields.Date(related='weight_loss_id.date', store=True)
    state = fields.Selection(related='weight_loss_id.state', store=True)
    product_id = fields.Many2one('product.product', string='Item', required=True,
                                 domain="[('is_storable', '=', True)]")
    tracking = fields.Selection(related='product_id.tracking')
    lot_id = fields.Many2one(
        'stock.lot', string='Batch',
        domain="[('product_id', '=', product_id), ('company_id', 'in', [company_id, False])]",
    )
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    quant_location_id = fields.Many2one('stock.location', string='Shelf', compute='_compute_stock',
                                        store=True, readonly=False)
    received_on = fields.Date(compute='_compute_stock', store=True, readonly=False,
                              help='When the batch came into this location.')
    days_held = fields.Integer(string='Days', compute='_compute_days', store=True)
    system_qty = fields.Float(string='In System', digits='Product Unit', compute='_compute_stock',
                              store=True, readonly=False)
    weighed_qty = fields.Float(string='Weighed Now', digits='Product Unit')
    loss_qty = fields.Float(string='Loss', digits='Product Unit', compute='_compute_loss', store=True)
    loss_pct = fields.Float(string='Loss %', digits=(5, 2), compute='_compute_loss', store=True, aggregator='avg')
    loss_per_day = fields.Float(string='% a Day', digits=(5, 2), compute='_compute_loss', store=True,
                                aggregator='avg')
    allowed_pct = fields.Float(string='Normal %', digits=(5, 2), compute='_compute_allowed', store=True,
                               readonly=False, aggregator='avg')
    over_limit = fields.Boolean(string='Above Normal', compute='_compute_loss', store=True)
    unit_cost = fields.Float(digits='Product Price', compute='_compute_unit_cost', store=True, readonly=False)
    currency_id = fields.Many2one(related='company_id.currency_id')
    value = fields.Monetary(string='Loss Value', compute='_compute_value', store=True)
    note = fields.Char()

    def _quants(self):
        self.ensure_one()
        return self.env['stock.quant'].search([
            ('location_id', 'child_of', self.weight_loss_id.location_id.id),
            ('company_id', '=', self.weight_loss_id.company_id.id),
            ('product_id', '=', self.product_id.id),
            ('lot_id', '=', self.lot_id.id or False),
        ])

    @api.depends('product_id', 'lot_id', 'weight_loss_id.location_id')
    def _compute_stock(self):
        for line in self:
            if not line.product_id or not line.weight_loss_id.location_id:
                line.system_qty = 0.0
                continue
            quants = line._quants()
            line.system_qty = sum(quants.mapped('quantity'))
            held = quants.filtered(lambda q: q.quantity > 0)
            line.quant_location_id = held[:1].location_id
            dates = [d for d in held.mapped('in_date') if d]
            line.received_on = min(dates).date() if dates else False

    @api.depends('received_on', 'date')
    def _compute_days(self):
        for line in self:
            line.days_held = (line.date - line.received_on).days if line.received_on and line.date else 0

    @api.depends('product_id')
    def _compute_allowed(self):
        for line in self:
            line.allowed_pct = line.product_id.weight_loss_allowed

    @api.depends('system_qty', 'weighed_qty', 'allowed_pct', 'days_held')
    def _compute_loss(self):
        for line in self:
            loss = line.system_qty - line.weighed_qty if line.weighed_qty else 0.0
            line.loss_qty = loss
            line.loss_pct = (loss / line.system_qty * 100.0) if line.system_qty > 0 else 0.0
            line.loss_per_day = line.loss_pct / line.days_held if line.days_held > 0 else line.loss_pct
            line.over_limit = loss > 0 and line.loss_pct > line.allowed_pct + 1e-6

    @api.depends('product_id', 'company_id')
    def _compute_unit_cost(self):
        for line in self:
            line.unit_cost = line.product_id.with_company(line.company_id or self.env.company).standard_price

    @api.depends('loss_qty', 'unit_cost')
    def _compute_value(self):
        for line in self:
            line.value = max(line.loss_qty, 0.0) * line.unit_cost

    def _refresh_system_qty(self):
        """Sales or issues since the sheet was loaded change what the system
        holds; weigh against the current figure."""
        for line in self:
            line.system_qty = sum(line._quants().mapped('quantity'))

    def _check_ready(self):
        problems = []
        for line in self:
            name = '%s%s' % (line.product_id.display_name, line.lot_id and ' / %s' % line.lot_id.name or '')
            if line.uom_id.compare(line.weighed_qty, 0) <= 0:
                problems.append(_('%s: enter what it weighs now, or remove the line', name))
            elif line.uom_id.compare(line.weighed_qty, line.system_qty) > 0:
                problems.append(_('%(item)s: weighs more than the system holds (%(qty)s %(uom)s). '
                                  'Correct it with a Stock Count instead.',
                                  item=name, qty=line.system_qty, uom=line.uom_id.name))
            if line.product_id.tracking != 'none' and not line.lot_id:
                problems.append(_('%s: choose the batch', name))
        if problems:
            raise UserError('\n'.join(problems))


class StoresWeightLossReject(models.TransientModel):
    _name = 'stores.weight.loss.reject'
    _description = 'Reject Weight Loss'

    weight_loss_id = fields.Many2one('stores.weight.loss', required=True)
    reason = fields.Char(required=True)

    def action_reject(self):
        self.weight_loss_id.action_reject(self.reason)
        return {'type': 'ir.actions.act_window_close'}
