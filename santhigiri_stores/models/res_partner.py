# -*- coding: utf-8 -*-
from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    stores_category_ids = fields.Many2many(
        comodel_name='product.category',
        relation='res_partner_stores_category_rel',
        column1='partner_id',
        column2='category_id',
        string='Supplies Categories',
        help='Item categories this vendor supplies. Used to shortlist vendors '
             'when a Purchase Order is raised from an Indent.',
    )
