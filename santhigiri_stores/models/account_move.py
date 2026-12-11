# -*- coding: utf-8 -*-
"""3-way match on vendor bills (BRS P-07): Purchase Order <-> Receipt <-> Bill.

A bill line linked to a Purchase Order line may not bill more than was
received, nor at a rate above the order's, beyond the tolerances set in
the Stores settings. A bill with such exceptions is posted only after a
Purchase or Accounting Manager approves them with a reason; editing the
bill so that the exceptions change asks for approval again.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

APPROVER_GROUPS = ('purchase.group_purchase_manager', 'account.group_account_manager')


class AccountMove(models.Model):
    _inherit = 'account.move'

    stores_match_exceptions = fields.Text(
        string='3-Way Match Exceptions', compute='_compute_stores_match_exceptions',
        help='Billed beyond what was received, or above the order rate, past the tolerance.',
    )
    stores_match_approved = fields.Text(string='Approved Exceptions', readonly=True, copy=False)
    stores_match_reason = fields.Char(string='Exception Reason', readonly=True, copy=False, tracking=True)
    stores_match_approved_by_id = fields.Many2one('res.users', string='Exceptions Approved By',
                                                  readonly=True, copy=False)
    stores_match_approved_on = fields.Datetime(string='Exceptions Approved On', readonly=True, copy=False)

    @api.model
    def _stores_match_tolerances(self):
        params = self.env['ir.config_parameter'].sudo()
        return (float(params.get_param('santhigiri_stores.bill_price_tolerance_pct', 2.0)),
                float(params.get_param('santhigiri_stores.bill_qty_tolerance_pct', 0.0)))

    @api.depends('move_type', 'state', 'invoice_line_ids.quantity', 'invoice_line_ids.price_unit',
                 'invoice_line_ids.product_uom_id', 'invoice_line_ids.purchase_line_id')
    def _compute_stores_match_exceptions(self):
        price_tol, qty_tol = self._stores_match_tolerances()
        for move in self:
            move.stores_match_exceptions = '\n'.join(move._stores_match_problems(price_tol, qty_tol)) \
                if move.move_type == 'in_invoice' else False

    def _stores_match_problems(self, price_tol, qty_tol):
        self.ensure_one()
        problems = []
        for line in self.invoice_line_ids.filtered(lambda l: l.purchase_line_id and l.display_type == 'product'):
            pol = line.purchase_line_id
            uom = pol.product_uom_id
            name = pol.product_id.display_name
            billed_here = line.product_uom_id._compute_quantity(line.quantity, uom) if line.product_uom_id else line.quantity
            billed_before = 0.0
            for other in pol.invoice_lines.filtered(
                    lambda l: l.move_id != self and l.parent_state == 'posted' and l.display_type == 'product'):
                qty = other.product_uom_id._compute_quantity(other.quantity, uom) if other.product_uom_id else other.quantity
                billed_before += -qty if other.move_id.move_type == 'in_refund' else qty
            billed = billed_before + billed_here
            received = pol.qty_received
            if uom.compare(billed, received * (1 + qty_tol / 100)) > 0:
                problems.append(_('%(item)s: billed %(billed)s %(uom)s, received %(received)s %(uom)s',
                                  item=name, billed=round(billed, 3), received=round(received, 3), uom=uom.name))
            rate = line.product_uom_id._compute_price(line.price_unit, uom) if line.product_uom_id else line.price_unit
            rate = line.currency_id._convert(rate, pol.currency_id, self.company_id,
                                             self.invoice_date or fields.Date.context_today(self)) \
                if line.currency_id != pol.currency_id else rate
            if pol.price_unit and pol.currency_id.compare_amounts(rate, pol.price_unit * (1 + price_tol / 100)) > 0:
                problems.append(_('%(item)s: billed at %(rate)s, ordered at %(price)s (+%(pct)s%%)',
                                  item=name, rate=round(rate, 2), price=round(pol.price_unit, 2),
                                  pct=round((rate - pol.price_unit) / pol.price_unit * 100, 1)))
        return problems

    def _stores_match_needs_approval(self):
        self.ensure_one()
        return bool(self.stores_match_exceptions) and self.stores_match_exceptions != self.stores_match_approved

    def _post(self, soft=True):
        blocked = self.filtered(lambda m: m.move_type == 'in_invoice' and m._stores_match_needs_approval())
        if blocked:
            raise UserError(_(
                '%(bill)s does not match its Purchase Order and receipt:\n%(problems)s\n\n'
                'A Purchase or Accounting Manager can approve these exceptions (Approve Exceptions).',
                bill=blocked[0].display_name, problems=blocked[0].stores_match_exceptions))
        return super()._post(soft=soft)

    def _stores_check_match_approver(self):
        if not any(self.env.user.has_group(group) for group in APPROVER_GROUPS):
            raise UserError(_('Only a Purchase or Accounting Manager can approve 3-way match exceptions.'))

    def action_open_match_approval(self):
        self.ensure_one()
        self._stores_check_match_approver()
        return {
            'type': 'ir.actions.act_window', 'name': _('Approve Exceptions - %s', self.display_name),
            'res_model': 'stores.bill.match.approve', 'view_mode': 'form', 'target': 'new',
            'context': {'default_move_id': self.id},
        }

    def action_approve_match_exceptions(self, reason):
        self._stores_check_match_approver()
        if not (reason or '').strip():
            raise UserError(_('Give the reason for accepting the exceptions.'))
        for move in self:
            move.write({
                'stores_match_approved': move.stores_match_exceptions,
                'stores_match_reason': reason.strip(),
                'stores_match_approved_by_id': self.env.uid,
                'stores_match_approved_on': fields.Datetime.now(),
            })
            move.message_post(body=_('3-way match exceptions approved: %(reason)s\n%(problems)s',
                                     reason=reason.strip(), problems=move.stores_match_exceptions))
        return True


class StoresBillMatchApprove(models.TransientModel):
    _name = 'stores.bill.match.approve'
    _description = 'Approve 3-Way Match Exceptions'

    move_id = fields.Many2one('account.move', required=True)
    exceptions = fields.Text(related='move_id.stores_match_exceptions')
    reason = fields.Char(required=True)

    def action_approve(self):
        self.move_id.action_approve_match_exceptions(self.reason)
        return {'type': 'ir.actions.act_window_close'}
