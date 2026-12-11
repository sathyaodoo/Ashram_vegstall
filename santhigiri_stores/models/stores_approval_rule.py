# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class StoresApprovalRule(models.Model):
    """One approval step an Indent may have to clear.

    When an Indent is submitted every active rule that matches it - on
    estimated value, department and item category - becomes a step, and the
    steps are cleared in order of their level. A rule with no department and
    no category applies to every Indent above its minimum amount.
    """
    _name = 'stores.approval.rule'
    _description = 'Indent Approval Rule'
    _order = 'sequence, min_amount, id'

    name = fields.Char(string='Name', required=True)
    sequence = fields.Integer(
        string='Level', default=10,
        help='Steps are approved in ascending order of level.',
    )
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        comodel_name='res.company', string='Company',
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(
        comodel_name='res.currency',
        compute='_compute_currency_id',
    )
    min_amount = fields.Monetary(
        string='Minimum Amount', currency_field='currency_id',
        help='The rule applies when the estimated value of the Indent is at '
             'least this amount. Zero applies to every Indent.',
    )
    department_ids = fields.Many2many(
        comodel_name='stock.location',
        relation='stores_approval_rule_location_rel',
        column1='rule_id', column2='location_id',
        string='Departments',
        domain="[('is_stores_location', '=', True)]",
        help='Leave empty to apply to every department.',
    )
    categ_ids = fields.Many2many(
        comodel_name='product.category',
        relation='stores_approval_rule_categ_rel',
        column1='rule_id', column2='categ_id',
        string='Item Categories',
        help='The rule applies when the Indent holds at least one item from '
             'these categories. Leave empty to apply to every item.',
    )
    group_id = fields.Many2one(
        comodel_name='res.groups', string='Approver Group', required=True,
        help='Members of this group can approve this step.',
    )

    @api.depends('company_id')
    def _compute_currency_id(self):
        for rule in self:
            rule.currency_id = (rule.company_id or self.env.company).currency_id

    @api.constrains('min_amount')
    def _check_min_amount(self):
        for rule in self:
            if rule.min_amount < 0:
                raise ValidationError(_('The Minimum Amount cannot be negative.'))

    def _applies_to(self, indent):
        self.ensure_one()
        currency = indent.company_id.currency_id
        if currency.compare_amounts(indent.amount_estimated, self.min_amount) < 0:
            return False
        if self.department_ids and indent.department_id not in self.department_ids:
            return False
        if self.categ_ids and not indent.line_ids.product_id.categ_id.filtered_domain(
            [('id', 'child_of', self.categ_ids.ids)]
        ):
            return False
        return True

    @api.model
    def _rules_for(self, indent):
        return self.search([
            ('company_id', 'in', [indent.company_id.id, False]),
        ]).filtered(lambda rule: rule._applies_to(indent))
