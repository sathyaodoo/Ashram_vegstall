from odoo import fields, models


class HrExpense(models.Model):

    _inherit = 'hr.expense'

    # Which client visit the expense was spent on, when it was raised from
    # one. Kept after the visit is gone rather than taking the expense with
    # it: the money was still spent, and an expense is a financial record.
    iza_client_visit_id = fields.Many2one(
        'iza.client.visit',
        string="Client Visit",
        index='btree_not_null',
        ondelete='set null',
        readonly=True,
        copy=False,
    )
