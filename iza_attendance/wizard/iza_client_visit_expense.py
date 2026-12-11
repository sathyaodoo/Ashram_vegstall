from odoo import _, api, fields, models
from odoo.exceptions import UserError


class IzaClientVisitExpense(models.TransientModel):
    """Raise an expense from a client visit, already submitted.

    A wizard rather than the expense form itself: the expense form asks for
    everything an accountant might need, while someone standing at a client's
    door with a receipt in hand needs a category, an amount and a photo. The
    employee, the project's analytic account and the link back to the visit
    all come from the visit, so none of them are asked.
    """

    _name = 'iza.client.visit.expense'
    _description = 'Create Expense from Client Visit'

    visit_id = fields.Many2one('iza.client.visit', string="Client Visit", required=True, readonly=True)
    employee_id = fields.Many2one(related='visit_id.employee_id')
    project_id = fields.Many2one(related='visit_id.project_id')
    company_id = fields.Many2one(related='visit_id.company_id')
    currency_id = fields.Many2one(related='company_id.currency_id')

    product_id = fields.Many2one(
        'product.product',
        string="Category",
        required=True,
        domain="[('can_be_expensed', '=', True), '|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )
    name = fields.Char(string="Description", required=True)
    date = fields.Date(string="Expense Date", required=True, default=fields.Date.context_today)
    total_amount = fields.Monetary(string="Total", required=True, currency_field='currency_id')
    payment_mode = fields.Selection(
        [
            ('own_account', "Employee (to reimburse)"),
            ('company_account', "Company"),
        ],
        string="Paid By",
        required=True,
        default='own_account',
    )
    attachment_ids = fields.Many2many(
        'ir.attachment',
        'iza_client_visit_expense_ir_attachments_rel',
        'wizard_id',
        'attachment_id',
        string="Receipts",
    )

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id and not self.name:
            self.name = self.product_id.display_name

    def action_create_expense(self):
        self.ensure_one()
        if self.total_amount <= 0:
            raise UserError(_("Enter the amount that was spent."))
        # `project_id` in the context is how project_hr_expense charges an
        # expense to a project's analytic account; passing it the same way
        # keeps that rule in one place.
        expense = self.env['hr.expense'].with_context(project_id=self.project_id.id).create({
            'name': self.name,
            'employee_id': self.employee_id.id,
            'product_id': self.product_id.id,
            'date': self.date,
            'payment_mode': self.payment_mode,
            'company_id': self.company_id.id,
            'iza_client_visit_id': self.visit_id.id,
            # The amount spent is what the receipt says, whatever the
            # category's default unit cost: one unit at the receipt's price.
            'quantity': 1,
            'price_unit': self.total_amount,
            'total_amount_currency': self.total_amount,
        })
        if self.attachment_ids:
            # Moved onto the expense rather than copied: they were uploaded
            # for it, and the wizard is thrown away the moment this returns.
            self.attachment_ids.write({'res_model': 'hr.expense', 'res_id': expense.id})
            expense.message_main_attachment_id = self.attachment_ids[0]
        # Straight on to the approver: the visit is the whole claim, so there
        # is nothing left to gather later. Odoo 19 has no expense reports any
        # more - an expense is submitted on its own - so this is the same step
        # as the expense's Submit button, and every check and the approver's
        # activity behave exactly as if it had been clicked.
        expense.action_submit()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _(
                    "Expense \"%(expense)s\" submitted for %(employee)s.",
                    expense=expense.name,
                    employee=expense.employee_id.name,
                ),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
