# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, fields, models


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

    points_validity_days = fields.Integer(
        string='Points Expire After (days)',
        help='Points earned on a bill are taken off the card this many days '
             'later, if not used by then (oldest points are used first). '
             '0: points never expire. A change applies to all points, '
             'including those already earned.',
    )

    pos_redeem_otp = fields.Boolean(
        string='OTP to Redeem', default=True,
        help='Using points at the POS needs a one-time code sent by SMS to the '
             "customer's mobile.",
    )

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ['pos_whole_points', 'pos_excluded_preset_ids',
                                                        'pos_redeem_otp']

    def _santhigiri_needs_otp(self):
        self.ensure_one()
        return self.program_type == 'loyalty' and self.pos_redeem_otp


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


class LoyaltyHistory(models.Model):
    _inherit = 'loyalty.history'

    # Points taken off by the expiry job (kept apart from points used on bills).
    santhigiri_expiry = fields.Boolean(string='Expiry', readonly=True)


class LoyaltyCard(models.Model):
    _inherit = 'loyalty.card'

    points_validity_days = fields.Integer(related='program_id.points_validity_days')
    next_expiry_points = fields.Float(string='Points Expiring Next', compute='_compute_next_expiry')
    next_expiry_date = fields.Date(string='Next Expiry On', compute='_compute_next_expiry')

    def _santhigiri_points_batches(self):
        """Points still on the card, by when they were earned, oldest first:
        [(earned on, points left)]. Points used on bills and points expired
        come off the oldest first."""
        self.ensure_one()
        history = self.history_ids.sorted(lambda h: (h.create_date, h.id))
        consumed = sum(h.used for h in history)
        batches = []
        for line in history.filtered(lambda h: h.issued > 0):
            left = line.issued - consumed
            consumed = max(consumed - line.issued, 0.0)
            if left > 0:
                batches.append((line.create_date, left))
        # Never more than the card holds (balance changed by hand, refunds).
        room = max(self.points, 0.0)
        capped = []
        for date, left in reversed(batches):
            take = min(left, room)
            room -= take
            if take > 0:
                capped.append((date, take))
        return list(reversed(capped))

    @api.depends('points', 'history_ids.issued', 'history_ids.used', 'program_id.points_validity_days')
    def _compute_next_expiry(self):
        for card in self:
            card.next_expiry_points = 0.0
            card.next_expiry_date = False
            days = card.program_id.points_validity_days
            if days <= 0 or not card.id:
                continue
            batches = card._santhigiri_points_batches()
            if batches:
                expiry = (batches[0][0] + timedelta(days=days)).date()
                card.next_expiry_date = expiry
                card.next_expiry_points = sum(
                    left for date, left in batches if (date + timedelta(days=days)).date() == expiry)

    @api.model
    def _cron_expire_points(self):
        """Daily: take expired points off the cards, with a history line."""
        programs = self.env['loyalty.program'].sudo().with_context(active_test=False).search(
            [('points_validity_days', '>', 0)])
        now = fields.Datetime.now()
        for program in programs:
            cutoff = now - timedelta(days=program.points_validity_days)
            cards = self.sudo().search([('program_id', '=', program.id), ('points', '>', 0)])
            for card in cards:
                expired = sum(left for date, left in card._santhigiri_points_batches() if date <= cutoff)
                expired = program.currency_id.round(expired) if program.currency_id else expired
                if expired <= 0:
                    continue
                card.with_context(loyalty_no_mail=True).points = card.points - expired
                self.env['loyalty.history'].sudo().create({
                    'card_id': card.id,
                    'description': _('Points expired (not used within %s days)', program.points_validity_days),
                    'used': expired,
                    'santhigiri_expiry': True,
                })
