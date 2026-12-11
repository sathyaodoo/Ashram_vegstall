# -*- coding: utf-8 -*-
from odoo import fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    # Same relation as stock.location.stores_user_ids, seen from the user.
    # The record rules for Department Users read this field.
    stores_department_ids = fields.Many2many(
        comodel_name='stock.location',
        relation='stores_location_user_rel',
        column1='user_id',
        column2='location_id',
        string='Stores Departments',
        domain="[('is_stores_location', '=', True)]",
        help='Departments this user raises Requisitions and Indents for.',
    )
