# -*- coding: utf-8 -*-
import logging

_logger = logging.getLogger(__name__)


def post_init_hook(env):
    """Set the kitchen up in every company that already has a Kitchen.

    The Stores module creates the department locations; the Kitchen only
    adds the Ready Food location and the Cooking operation type next to
    them. A company created later is set up from Kitchen > Configuration.
    """
    for company in env['res.company'].search([]):
        if company._kitchen_find_department('KIT'):
            company._kitchen_setup()
            _logger.info('santhigiri_kitchen: set up %s.', company.name)
