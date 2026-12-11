# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class StockLocation(models.Model):
    _inherit = 'stock.location'

    is_stores_location = fields.Boolean(
        string='Stores Location',
        help='Tick to make this location available in the Stores app as the '
             'Main Store or as a consuming department.',
    )
    is_main_store = fields.Boolean(
        string='Main Store',
        help='The single central stock-holding location. Goods are received '
             'here and issued from here to the departments.',
    )
    dept_code = fields.Char(
        string='Department Code',
        size=8,
        help='Short code shown on printed documents, e.g. KIT, JUI, BAK.',
    )
    stores_user_ids = fields.Many2many(
        comodel_name='res.users',
        relation='stores_location_user_rel',
        column1='location_id',
        column2='user_id',
        string='Department Users',
        help='Users who raise Requisitions and Indents for this department. '
             'A Department User only sees the documents of the departments '
             'listed against them.',
    )
    stores_categ_ids = fields.Many2many(
        comodel_name='product.category',
        relation='stores_location_categ_rel',
        column1='location_id',
        column2='categ_id',
        string='Allowed Item Categories',
        help='When set, this department can only request items from these '
             'categories (and their sub-categories). Leave empty to allow '
             'any item.',
    )
    stores_note = fields.Char(string='Note')
    stores_analytic_account_id = fields.Many2one(
        'account.analytic.account', string='Cost Centre',
        help="Default cost centre of this department's Indents; carried to the Purchase Order lines.",
    )

    @api.constrains('is_main_store', 'company_id')
    def _check_single_main_store(self):
        for location in self:
            if not location.is_main_store:
                continue
            other = self.search([
                ('is_main_store', '=', True),
                ('id', '!=', location.id),
                ('company_id', 'in', [location.company_id.id, False]),
            ], limit=1)
            if other:
                raise ValidationError(_(
                    'Only one location can be the Main Store. %(other)s is '
                    'already marked as the Main Store.',
                    other=other.display_name,
                ))

    @api.constrains('is_stores_location', 'usage')
    def _check_stores_location_usage(self):
        for location in self:
            if location.is_stores_location and location.usage != 'internal':
                raise ValidationError(_(
                    'A Stores location must be an internal location. '
                    '%(name)s is of type "%(usage)s".',
                    name=location.display_name, usage=location.usage,
                ))

    @api.model
    def _get_main_store(self, raise_if_not_found=True):
        """Return the central stock-holding location for the active company."""
        store = self.search([
            ('is_main_store', '=', True),
            ('company_id', 'in', [self.env.company.id, False]),
        ], limit=1)
        if not store and raise_if_not_found:
            raise ValidationError(_(
                'No Main Store is configured. Open Stores > Configuration > '
                'Departments and tick "Main Store" on your central '
                'stock-holding location.'
            ))
        return store

    def _stores_allows_product(self, product):
        """Whether this department may request ``product``."""
        self.ensure_one()
        if not self.stores_categ_ids:
            return True
        return bool(product.categ_id.filtered_domain([
            ('id', 'child_of', self.stores_categ_ids.ids),
        ]))
