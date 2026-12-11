# -*- coding: utf-8 -*-
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockWarehouseOrderpoint(models.Model):
    """Reordering rules on the Main Store raise Indents, not RFQs.

    Staples such as rice, oil and sugar keep a min/max rule on the Main
    Store. Instead of the standard scheduler buying straight away, the
    shortfall goes onto a draft Indent so it passes the same approval as any
    other request. Keep these rules on the Manual trigger so the standard
    scheduler leaves them alone.
    """
    _inherit = 'stock.warehouse.orderpoint'

    stores_auto_indent = fields.Boolean(
        string='Auto Indent',
        help='Let the daily Stores job raise an Indent for this rule when the '
             'forecast drops below the minimum.',
    )
    stores_below_min = fields.Boolean(
        string='Below Minimum',
        compute='_compute_stores_below_min',
        search='_search_stores_below_min',
        help='On-hand quantity in the location is under the minimum.',
    )

    @api.depends('qty_on_hand', 'product_min_qty')
    def _compute_stores_below_min(self):
        for orderpoint in self:
            orderpoint.stores_below_min = orderpoint.product_uom.compare(
                orderpoint.qty_on_hand, orderpoint.product_min_qty,
            ) < 0

    def _search_stores_below_min(self, operator, value):
        if operator not in ('in', 'not in'):
            return NotImplemented
        # On hand is computed from the quants, so it cannot be searched in
        # SQL; the Stores locations hold a few hundred rules at most.
        below = self.search([('location_id.is_stores_location', '=', True)]).filtered(
            'stores_below_min'
        )
        wanted = True in value
        return [('id', 'in' if wanted == (operator == 'in') else 'not in', below.ids)]

    def _stores_open_indent_qty(self):
        """Quantity of this product already on open Main Store Indents."""
        self.ensure_one()
        lines = self.env['stores.indent.line'].search([
            ('product_id', '=', self.product_id.id),
            ('department_id', '=', self.location_id.id),
            ('state', 'in', ('draft', 'submitted', 'approved', 'part_po')),
        ])
        return sum(
            line.product_uom_id._compute_quantity(line.pending_qty, self.product_uom)
            for line in lines
        )

    def _stores_create_indents(self):
        """One draft Indent per Main Store for the rules that need ordering.

        Quantities still pending on an open Indent are taken off, so running
        this again before the first Indent is ordered does not double up.
        """
        indents = self.env['stores.indent']
        rules = self.filtered(lambda op: op.location_id.is_main_store)
        for location in rules.location_id:
            lines = []
            for orderpoint in rules.filtered(lambda op: op.location_id == location):
                qty = orderpoint.qty_to_order - orderpoint._stores_open_indent_qty()
                if orderpoint.product_uom.compare(qty, 0.0) <= 0:
                    continue
                lines.append(fields.Command.create({
                    'product_id': orderpoint.product_id.id,
                    'product_uom_id': orderpoint.product_uom.id,
                    'product_qty': qty,
                    'remarks': _('Reordering rule %s', orderpoint.name),
                }))
            if not lines:
                continue
            indent = indents.create({
                'department_id': location.id,
                'company_id': location.company_id.id or self.env.company.id,
                'notes': _('Raised from reordering rules.'),
                'purpose': _('Stock below minimum level'),
                'line_ids': lines,
            })
            indent.message_post(body=Markup(_(
                'Raised automatically from the reordering rules of %(loc)s.'
            )) % {'loc': location.display_name})
            indents |= indent
        return indents

    def action_stores_create_indent(self):
        indents = self._stores_create_indents()
        if not indents:
            raise UserError(_(
                'Nothing to indent: the selected rules are on a location '
                'other than the Main Store, need nothing, or are already '
                'covered by an open Indent.'
            ))
        action = {
            'type': 'ir.actions.act_window',
            'name': _('Indents'),
            'res_model': 'stores.indent',
            'view_mode': 'list,form',
            'domain': [('id', 'in', indents.ids)],
        }
        if len(indents) == 1:
            action.update({'view_mode': 'form', 'res_id': indents.id})
        return action

    @api.model
    def _cron_stores_create_indents(self):
        orderpoints = self.search([
            ('stores_auto_indent', '=', True),
            ('location_id.is_main_store', '=', True),
        ])
        for company in orderpoints.company_id:
            orderpoints.filtered(
                lambda op: op.company_id == company
            ).with_company(company)._stores_create_indents()
