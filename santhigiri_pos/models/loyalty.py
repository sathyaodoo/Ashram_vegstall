# -*- coding: utf-8 -*-
from odoo import api, fields, models


class LoyaltyProgram(models.Model):
    _inherit = 'loyalty.program'

    pos_whole_points = fields.Boolean(
        string='Whole Points Only',
        help='Points earned on a bill are rounded down to whole points '
             '(1 point per Rs 100: a Rs 450 bill earns 4 points, not 4.5).',
    )
    pos_excluded_preset_ids = fields.Many2many(
        'pos.preset', 'loyalty_program_pos_excluded_preset_rel', 'program_id', 'preset_id',
        string='No Points For',
        help='Order types that neither earn nor use points, e.g. Swiggy and '
             'Zomato orders.',
    )

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ['pos_whole_points', 'pos_excluded_preset_ids']


class LoyaltyReward(models.Model):
    _inherit = 'loyalty.reward'

    pos_min_order_amount = fields.Monetary(
        string='Minimum Bill',
        help='The reward can only be used on a bill of at least this amount '
             '(taxes included, before the reward).',
    )
    pos_once_per_order = fields.Boolean(
        string='Once per Bill',
        help='The reward can be used only once on the same bill.',
    )

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ['pos_min_order_amount', 'pos_once_per_order']
