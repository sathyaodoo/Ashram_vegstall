# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    stores_bill_date_tolerance_days = fields.Integer(
        string='Bill Date Tolerance (days)',
        default=1,
        config_parameter='santhigiri_stores.bill_date_tolerance_days',
        help='On a Local Purchase, a Bill Date differing from the Purchase '
             'Order date by more than this many days requires a Reason and a '
             'supporting Bill Image.',
    )
    stores_bill_price_tolerance_pct = fields.Float(
        string='Bill Price Tolerance (%)', default=2.0,
        config_parameter='santhigiri_stores.bill_price_tolerance_pct',
        help='A vendor bill rate above the Purchase Order rate by more than this '
             'needs a Purchase or Accounting Manager to approve the exception.',
    )
    stores_bill_qty_tolerance_pct = fields.Float(
        string='Bill Quantity Tolerance (%)', default=0.0,
        config_parameter='santhigiri_stores.bill_qty_tolerance_pct',
        help='Billing more than was received by more than this needs the same approval.',
    )
    stores_expiry_alert_days = fields.Char(
        related='company_id.stores_expiry_alert_days', readonly=False,
    )
    stores_expiry_alert_user_ids = fields.Many2many(
        related='company_id.stores_expiry_alert_user_ids', readonly=False,
    )
    stores_main_store_id = fields.Many2one(
        comodel_name='stock.location',
        string='Main Store',
        domain="[('usage', '=', 'internal')]",
        compute='_compute_stores_main_store_id',
        inverse='_inverse_stores_main_store_id',
        readonly=False,
        help='The single central stock-holding location.',
    )

    @api.depends('company_id')
    def _compute_stores_main_store_id(self):
        location_model = self.env['stock.location']
        for setting in self:
            setting.stores_main_store_id = location_model.search([
                ('is_main_store', '=', True),
                ('company_id', 'in', [setting.company_id.id, False]),
            ], limit=1)

    def _inverse_stores_main_store_id(self):
        location_model = self.env['stock.location']
        for setting in self:
            if not setting.stores_main_store_id:
                continue
            current = location_model.search([
                ('is_main_store', '=', True),
                ('company_id', 'in', [setting.company_id.id, False]),
                ('id', '!=', setting.stores_main_store_id.id),
            ])
            # Clear the old flag first, the single-Main-Store constraint
            # rejects two locations carrying it at the same time.
            current.write({'is_main_store': False})
            setting.stores_main_store_id.write({
                'is_stores_location': True,
                'is_main_store': True,
            })
