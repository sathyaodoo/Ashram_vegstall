# -*- coding: utf-8 -*-
#: The company that runs the Restaurant and the Supermarket.
RETAIL_COMPANY = 'Santhigiri Restaurant & Total Mart'


def post_init_hook(env):
    env['res.company'].search([('name', '=', RETAIL_COMPANY)]).write({'hide_institution_fields': True})
