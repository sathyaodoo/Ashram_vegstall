# -*- coding: utf-8 -*-
from odoo import models


class StoresStockCount(models.Model):
    _inherit = 'stores.stock.count'

    def _can_approve(self):
        """The Supermarket Manager approves the Supermarket's counts."""
        return super()._can_approve() or (
            self.location_id.is_supermarket
            and self.env.user.has_group('santhigiri_supermarket.group_supermarket_manager')
        )
