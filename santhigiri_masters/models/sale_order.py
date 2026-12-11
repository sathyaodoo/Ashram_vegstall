# -*- coding: utf-8 -*-
"""Credit control on Sales Orders (BRS 4.2): an order taking a customer
over the credit limit needs one level of approval (Sales Manager)."""
from odoo import _, fields, models
from odoo.exceptions import UserError

CREDIT_APPROVAL_STATES = [
    ('to_approve', 'Waiting Credit Approval'),
    ('approved', 'Credit Approved'),
]


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    credit_approval_state = fields.Selection(CREDIT_APPROVAL_STATES, string='Credit Approval',
                                             copy=False, readonly=True, tracking=True)
    credit_approved_amount = fields.Monetary(string='Credit Approved For', copy=False, readonly=True)
    credit_approved_by_id = fields.Many2one('res.users', string='Credit Approved By', copy=False, readonly=True)

    def _masters_needs_credit_approval(self):
        self.ensure_one()
        if not self.partner_credit_warning:
            return False
        return not (self.credit_approval_state == 'approved'
                    and self.currency_id.compare_amounts(self.amount_total, self.credit_approved_amount) <= 0)

    def action_confirm(self):
        for order in self:
            order.partner_id._check_customer_approved()
            if order._masters_needs_credit_approval():
                raise UserError(_(
                    '%(order)s takes %(customer)s over the credit limit. '
                    'Request credit approval from a Sales Manager first.\n\n%(warning)s',
                    order=order.name, customer=order.partner_id.commercial_partner_id.display_name,
                    warning=order.partner_credit_warning))
        return super().action_confirm()

    def action_request_credit_approval(self):
        group = self.env.ref('sales_team.group_sale_manager')
        for order in self:
            order.credit_approval_state = 'to_approve'
            managers = self.env['res.users'].sudo().search([
                ('all_group_ids', 'in', group.id), ('share', '=', False),
                ('company_ids', 'in', order.company_id.id),
            ], limit=5)
            for manager in managers:
                order.activity_schedule(
                    'mail.mail_activity_data_todo', user_id=manager.id,
                    summary=_('Approve credit: %s', order.partner_id.commercial_partner_id.display_name),
                    note=order.partner_credit_warning)
        return True

    def action_approve_credit(self):
        if not self.env.user.has_group('sales_team.group_sale_manager'):
            raise UserError(_('Only a Sales Manager can approve credit.'))
        prefix = _('Approve credit')
        for order in self:
            order.write({'credit_approval_state': 'approved', 'credit_approved_amount': order.amount_total,
                         'credit_approved_by_id': self.env.uid})
            order.activity_ids.filtered(lambda a: a.summary and a.summary.startswith(prefix)) \
                .action_feedback(feedback=_('Credit approved by %s', self.env.user.name))
        return True
