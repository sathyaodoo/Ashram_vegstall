# -*- coding: utf-8 -*-
"""Discount master: the percentage discounts a counter may give.

At the POS the cashier taps Discount and picks one: it is applied to the
selected item or to the whole bill, with its reason already filled in (so
no reason is asked at Payment) and logged with the other discounts.
"""
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class PosDiscount(models.Model):
    _name = 'santhigiri.pos.discount'
    _description = 'Discount'
    _inherit = ['pos.load.mixin']
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    percent = fields.Float(string='Discount %', required=True, digits=(5, 2))
    apply_on = fields.Selection([
        ('line', 'Selected item'),
        ('order', 'Whole bill'),
    ], string='Applies To', required=True, default='line')
    reason_id = fields.Many2one(
        'pos.control.reason', string='Reason', domain=[('for_discount', '=', True)],
        help='Logged with the discount. Empty: the cashier picks a reason at Payment.')
    pos_categ_ids = fields.Many2many(
        'pos.category', string='Item Categories',
        help='Only items of these categories (and their sub-categories). Empty: every item.')
    config_ids = fields.Many2many('pos.config', string='Counters', help='Empty: every counter.')
    manager_only = fields.Boolean(
        string='Manager Only', help='Only a cashier logged in with a manager PIN can give it.')
    date_from = fields.Date(string='Valid From')
    date_to = fields.Date(string='Valid To')
    company_id = fields.Many2one('res.company', string='Company', default=lambda self: self.env.company,
                                 help='Empty: every company.')

    @api.constrains('percent')
    def _check_percent(self):
        for discount in self:
            if not 0 < discount.percent <= 100:
                raise ValidationError(_('%s: the discount must be more than 0%% and at most 100%%.', discount.name))

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for discount in self:
            if discount.date_from and discount.date_to and discount.date_from > discount.date_to:
                raise ValidationError(_('%s: Valid To is before Valid From.', discount.name))

    @api.depends('name', 'percent')
    def _compute_display_name(self):
        for discount in self:
            discount.display_name = '%s (%g%%)' % (discount.name or '', discount.percent)

    @api.model
    def _load_pos_data_domain(self, data, config):
        today = fields.Date.context_today(self)
        return [
            ('company_id', 'in', [False, config.company_id.id]),
            '|', ('config_ids', '=', False), ('config_ids', 'in', config.id),
            '|', ('date_to', '=', False), ('date_to', '>=', today),
        ]

    @api.model
    def _load_pos_data_fields(self, config):
        return ['id', 'name', 'sequence', 'percent', 'apply_on', 'reason_id', 'pos_categ_ids',
                'manager_only', 'date_from', 'date_to']
