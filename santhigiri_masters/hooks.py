# -*- coding: utf-8 -*-
def post_init_hook(env):
    """Credit limits only warn (and so only need approval here) when the
    company has them switched on."""
    env['res.company'].search([]).write({'account_use_credit_limit': True})
