# -*- coding: utf-8 -*-
"""Repacking: bulk stock packed into smaller packs kept as their own items.

5 kg of honey (bulk item, bought by kg) becomes 19 packs of Honey 250 g
(pack item, sold by the piece, its own barcode). Posting the entry takes the
bulk off the Supermarket's stock (oldest expiry first) and puts the packs
in, with the bulk's batch expiry. Each pack costs its share of the bulk used,
loss and packing material included: that is its Latest Cost, so its rates
follow its margins (Today's Rates).
"""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    supermarket_repack_from_id = fields.Many2one(
        'product.product', string='Repacked From', index='btree_not_null',
        help='Bulk item this pack is filled from, e.g. Honey (kg) for Honey 250 g.')
    supermarket_repack_size = fields.Float(
        string='Bulk per Pack', digits='Product Unit',
        help='Bulk used for one pack, in the bulk item\'s unit: 0.25 (kg) for a 250 g pack.')
    supermarket_repack_uom_id = fields.Many2one(related='supermarket_repack_from_id.uom_id', string='Bulk Unit')


class SupermarketRepack(models.Model):
    _name = 'supermarket.repack'
    _description = 'Repacking'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', readonly=True, copy=False, default=lambda self: _('New'))
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, readonly=True)
    date = fields.Date(string='Packed On', required=True, default=fields.Date.context_today, tracking=True)
    state = fields.Selection([('draft', 'Draft'), ('done', 'Done'), ('cancel', 'Cancelled')],
                             default='draft', required=True, readonly=True, tracking=True, copy=False)
    location_id = fields.Many2one(
        'stock.location', string='Location', required=True, domain="[('usage', '=', 'internal')]",
        default=lambda self: self.env.company._supermarket_warehouse().lot_stock_id,
        help='Where the bulk is taken from and the packs are put.')
    bulk_product_id = fields.Many2one('product.product', string='Bulk Item', required=True, tracking=True)
    bulk_uom_id = fields.Many2one(related='bulk_product_id.uom_id', string='Unit')
    bulk_qty = fields.Float(string='Bulk Used', digits='Product Unit', tracking=True,
                            help='How much of the bulk item was taken for packing, loss included.')
    bulk_available_qty = fields.Float(string='In Stock', compute='_compute_bulk_available', digits='Product Unit')
    bulk_cost = fields.Float(
        string='Bulk Cost', digits='Product Price',
        help='Cost per unit of the bulk item, without GST: its Latest Cost when the entry is made.')
    line_ids = fields.One2many('supermarket.repack.line', 'repack_id', string='Packs Made', copy=True)
    material_ids = fields.One2many('supermarket.repack.material', 'repack_id', string='Packing Material', copy=True)
    packed_qty = fields.Float(string='Bulk in Packs', compute='_compute_totals', digits='Product Unit')
    loss_qty = fields.Float(string='Loss', compute='_compute_totals', digits='Product Unit',
                            help='Bulk used but not in the packs: spillage, sample, moisture.')
    loss_pct = fields.Float(string='Loss %', compute='_compute_totals', digits=(16, 2))
    material_cost = fields.Float(string='Packing Material Cost', compute='_compute_totals', digits='Product Price')
    total_cost = fields.Float(string='Total Cost', compute='_compute_totals', digits='Product Price')
    lot_ids = fields.Many2many('stock.lot', string='Bulk Batches', readonly=True, copy=False)
    move_ids = fields.Many2many('stock.move', string='Stock Moves', readonly=True, copy=False)
    note = fields.Text()

    @api.depends('bulk_product_id', 'location_id')
    def _compute_bulk_available(self):
        for entry in self:
            entry.bulk_available_qty = entry.bulk_product_id.with_context(
                location=entry.location_id.id).qty_available if entry.bulk_product_id and entry.location_id else 0.0

    @api.depends('bulk_qty', 'bulk_cost', 'line_ids.qty', 'line_ids.size', 'material_ids.qty', 'material_ids.cost')
    def _compute_totals(self):
        for entry in self:
            entry.packed_qty = sum(line.qty * line.size for line in entry.line_ids)
            entry.loss_qty = entry.bulk_qty - entry.packed_qty
            entry.loss_pct = entry.loss_qty / entry.bulk_qty * 100 if entry.bulk_qty else 0.0
            entry.material_cost = sum(m.qty * m.cost for m in entry.material_ids)
            entry.total_cost = entry.bulk_qty * entry.bulk_cost + entry.material_cost

    @api.onchange('bulk_product_id')
    def _onchange_bulk_product_id(self):
        """The packs filled from this bulk item, ready for the counts."""
        bulk = self.bulk_product_id
        self.bulk_cost = bulk.product_tmpl_id.supermarket_last_cost or bulk.standard_price
        packs = self.env['product.product'].search([('supermarket_repack_from_id', '=', bulk.id)]) if bulk else []
        self.line_ids = [fields.Command.clear()] + [
            fields.Command.create({'product_id': pack.id, 'size': pack.supermarket_repack_size}) for pack in packs]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('supermarket.repack') or _('New')
        return super().create(vals_list)

    def unlink(self):
        if any(entry.state == 'done' for entry in self):
            raise UserError(_('A posted repacking cannot be deleted.'))
        return super().unlink()

    def action_cancel(self):
        self.filtered(lambda e: e.state == 'draft').state = 'cancel'

    def action_draft(self):
        self.filtered(lambda e: e.state == 'cancel').state = 'draft'

    # -- Posting ------------------------------------------------------------
    def _check_entry(self):
        self.ensure_one()
        lines = self.line_ids.filtered(lambda l: l.qty > 0)
        if not lines:
            raise UserError(_('Enter how many packs were made.'))
        if self.bulk_qty <= 0:
            raise UserError(_('Enter how much %s was used.', self.bulk_product_id.display_name))
        if any(line.size <= 0 for line in lines):
            raise UserError(_('Every pack needs its Bulk per Pack (e.g. 0.25 kg for a 250 g pack).'))
        if self.bulk_uom_id.compare(self.packed_qty, self.bulk_qty) > 0:
            raise UserError(_('The packs hold %(packed)s %(uom)s, more than the %(used)s %(uom)s used.',
                              packed=self.packed_qty, used=self.bulk_qty, uom=self.bulk_uom_id.name))
        if lines.product_id & self.bulk_product_id:
            raise UserError(_('The pack must be another item than the bulk item.'))
        return lines

    def _pack_costs(self, lines):
        """Each pack: its share of the total cost, by the bulk it holds."""
        costs = {}
        for line in lines:
            share = line.qty * line.size / self.packed_qty
            costs[line] = self.total_cost * share / line.qty
        return costs

    def _new_move(self, product, qty, uom, source, dest, price_unit=None):
        vals = {
            'product_id': product.id, 'product_uom_qty': qty, 'product_uom': uom.id,
            'location_id': source.id, 'location_dest_id': dest.id,
            'company_id': self.company_id.id, 'origin': self.name,
        }
        if price_unit is not None:
            vals['price_unit'] = price_unit
        return self.env['stock.move'].sudo().create(vals)

    def action_done(self):
        for entry in self:
            if entry.state != 'draft':
                continue
            lines = entry._check_entry()
            entry._post(lines)
        return True

    def _post(self, lines):
        self.ensure_one()
        company, stock = self.company_id, self.location_id
        production = self.bulk_product_id.with_company(company).property_stock_production
        if not production:
            raise UserError(_('No production location for %s.', company.name))

        # Bulk out (oldest expiry first) and packing material out.
        bulk = self._new_move(self.bulk_product_id, self.bulk_qty, self.bulk_uom_id, stock, production)
        materials = self.env['stock.move']
        for material in self.material_ids.filtered(lambda m: m.qty > 0):
            materials |= self._new_move(material.product_id, material.qty, material.product_id.uom_id,
                                        stock, production)
        out = bulk | materials
        out._action_confirm()
        out._action_assign()
        for move in out:
            if move.product_id.is_storable and move.product_uom.compare(move.quantity, move.product_uom_qty) < 0:
                raise UserError(_('Not enough %(item)s in %(location)s: %(qty)s %(uom)s needed.',
                                  item=move.product_id.display_name, location=stock.display_name,
                                  qty=move.product_uom_qty, uom=move.product_uom.name))
            if not move.product_id.is_storable:
                move.quantity = move.product_uom_qty
        out.picked = True
        out._action_done()
        bulk_lots = bulk.move_line_ids.lot_id

        # Packs in, at their cost, with the bulk's expiry.
        costs = self._pack_costs(lines)
        packs = self.env['stock.move']
        for line in lines:
            pack = line.product_id
            move = self._new_move(pack, line.qty, pack.uom_id, production, stock, price_unit=costs[line])
            move._action_confirm()
            lot = self.env['stock.lot']
            if pack.tracking != 'none':
                lot = self._pack_lot(pack, bulk_lots, costs[line])
            move.move_line_ids = [fields.Command.clear(), fields.Command.create({
                'product_id': pack.id, 'product_uom_id': pack.uom_id.id, 'quantity': line.qty,
                'location_id': production.id, 'location_dest_id': stock.id, 'lot_id': lot.id,
                'company_id': company.id,
            })]
            move.picked = True
            move._action_done()
            line.write({'lot_id': lot.id, 'unit_cost': costs[line]})
            packs |= move

        # The packs' cost: their rates follow (Today's Rates).
        for line in lines:
            line.product_id.product_tmpl_id.sudo().with_company(company).write(
                {'supermarket_last_cost': line.unit_cost})
        self.write({'state': 'done', 'lot_ids': [(6, 0, bulk_lots.ids)], 'move_ids': [(6, 0, (out | packs).ids)]})

    def _pack_lot(self, pack, bulk_lots, cost):
        """The packs' batch: this entry's reference, expiring with the bulk
        (or sooner, by the pack's own shelf life)."""
        vals = {'name': self.name, 'product_id': pack.id, 'company_id': self.company_id.id}
        expiries = [d for d in bulk_lots.mapped('expiration_date') if d] if 'expiration_date' in bulk_lots else []
        expiry = min(expiries) if expiries else False
        if pack.use_expiration_date and pack.expiration_time:
            own = fields.Datetime.now() + timedelta(days=pack.expiration_time)
            expiry = min(expiry, own) if expiry else own
        if expiry and 'expiration_date' in self.env['stock.lot']._fields:
            vals['expiration_date'] = expiry
        if 'supermarket_purchase_date' in self.env['stock.lot']._fields:
            vals.update(supermarket_purchase_date=self.date, supermarket_purchase_rate=cost)
        return self.env['stock.lot'].sudo().create(vals)

    def action_print_labels(self):
        self.ensure_one()
        return self.env.ref('santhigiri_supermarket.action_report_repack_labels').report_action(self)

    def _label_rows(self):
        """One sticker per pack."""
        rows = []
        for line in self.line_ids.filtered(lambda l: l.qty > 0):
            template = line.product_id.product_tmpl_id
            taxes = template._supermarket_taxes()
            rate = taxes.compute_all(template.list_price, currency=template.currency_id)['total_included'] \
                if taxes else template.list_price
            expiry = line.lot_id.expiration_date if 'expiration_date' in line.lot_id._fields else False
            row = {
                'name': line.product_id.display_name, 'barcode': line.product_id.barcode,
                'rate': rate, 'mrp': template.supermarket_mrp, 'currency': template.currency_id,
                'packed': self.date, 'expiry': expiry and fields.Date.to_date(expiry), 'batch': line.lot_id.name,
            }
            rows += [row] * int(line.qty)
        return rows


class SupermarketRepackLine(models.Model):
    _name = 'supermarket.repack.line'
    _description = 'Repacking: Packs Made'

    repack_id = fields.Many2one('supermarket.repack', required=True, ondelete='cascade', index=True)
    product_id = fields.Many2one('product.product', string='Pack Item', required=True)
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    size = fields.Float(string='Bulk per Pack', digits='Product Unit',
                        help='Bulk in one pack, in the bulk item\'s unit.')
    qty = fields.Float(string='Packs Made', digits='Product Unit')
    bulk_qty = fields.Float(string='Bulk in Packs', compute='_compute_bulk_qty', digits='Product Unit')
    unit_cost = fields.Float(string='Cost per Pack', digits='Product Price', readonly=True)
    lot_id = fields.Many2one('stock.lot', string='Batch', readonly=True)

    @api.depends('size', 'qty')
    def _compute_bulk_qty(self):
        for line in self:
            line.bulk_qty = line.size * line.qty

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id.supermarket_repack_size:
            self.size = self.product_id.supermarket_repack_size


class SupermarketRepackMaterial(models.Model):
    _name = 'supermarket.repack.material'
    _description = 'Repacking: Packing Material'

    repack_id = fields.Many2one('supermarket.repack', required=True, ondelete='cascade', index=True)
    product_id = fields.Many2one('product.product', string='Material', required=True,
                                 help='Covers, bottles, labels used for the packs.')
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    qty = fields.Float(string='Used', digits='Product Unit')
    cost = fields.Float(string='Unit Cost', digits='Product Price')

    @api.onchange('product_id')
    def _onchange_product_id(self):
        template = self.product_id.product_tmpl_id
        self.cost = template.supermarket_last_cost or self.product_id.standard_price
