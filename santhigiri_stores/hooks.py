# -*- coding: utf-8 -*-
import logging

_logger = logging.getLogger(__name__)


def post_init_hook(env):
    """Turn on the Inventory options the Stores process depends on.

    Departments are stock locations and issuing material is an internal
    transfer, so Storage Locations must be on. Doing it here means a fresh
    install works without anyone having to find the Inventory settings first.
    """
    multi_loc = env.ref('stock.group_stock_multi_locations',
                        raise_if_not_found=False)
    base_user = env.ref('base.group_user')
    if multi_loc and multi_loc not in base_user.implied_ids:
        base_user.write({'implied_ids': [(4, multi_loc.id)]})
        _logger.info('santhigiri_stores: enabled Storage Locations.')

    # Issues and returns are internal transfers, so every warehouse needs an
    # active internal operation type.
    for warehouse in env['stock.warehouse'].with_context(active_test=False).search([]):
        int_type = warehouse.int_type_id
        if int_type and not int_type.active:
            int_type.write({'active': True})
