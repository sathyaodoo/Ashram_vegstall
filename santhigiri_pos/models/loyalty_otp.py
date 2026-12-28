# -*- coding: utf-8 -*-
"""OTP to redeem loyalty points at the POS.

When a bill uses a customer's points, the POS asks for a one-time code
sent by SMS to the customer's mobile. The server sends the code, checks
it, and refuses the bill's points unless a code for that card was
verified in the last OTP_USE_MINUTES; the code is then used up.
"""
import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

OTP_DIGITS = 6
OTP_VALID_MINUTES = 5       # time to type the code after it is sent
OTP_USE_MINUTES = 15        # time to finish the bill after the code is verified
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 30
#: System parameter: '1' shows the code to the cashier (testing without SMS credits).
TEST_MODE_PARAM = 'santhigiri_pos.loyalty_otp_test_mode'


class SanthigiriLoyaltyOtp(models.Model):
    _name = 'santhigiri.loyalty.otp'
    _description = 'Loyalty Redemption OTP'
    _order = 'id desc'

    card_id = fields.Many2one('loyalty.card', required=True, ondelete='cascade', index=True)
    partner_id = fields.Many2one(related='card_id.partner_id', string='Customer')
    phone = fields.Char(string='Sent To', readonly=True)
    code_hash = fields.Char(readonly=True)
    expires_at = fields.Datetime(readonly=True)
    attempts = fields.Integer(readonly=True)
    state = fields.Selection([
        ('sent', 'Sent'),
        ('verified', 'Verified'),
        ('used', 'Used'),
        ('failed', 'Failed'),
    ], default='sent', readonly=True, index=True)
    verified_at = fields.Datetime(readonly=True)
    user_id = fields.Many2one('res.users', string='Cashier', default=lambda self: self.env.user, readonly=True)
    sms_error = fields.Char(readonly=True)

    @api.model
    def _hash(self, card_id, code):
        secret = self.env['ir.config_parameter'].sudo().get_param('database.secret', '')
        return hmac.new(secret.encode(), ('%s:%s' % (card_id, code)).encode(), hashlib.sha256).hexdigest()

    @api.model
    def _check_pos_user(self):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_('Only POS users can redeem loyalty points.'))

    @api.model
    def _mask(self, phone):
        digits = ''.join(ch for ch in phone if ch.isdigit())
        return '******' + digits[-4:] if len(digits) >= 4 else phone

    @api.model
    def pos_send_otp(self, card_id):
        """Send a new code to the card's customer. Returns what the POS shows."""
        self._check_pos_user()
        card = self.env['loyalty.card'].sudo().browse(card_id).exists()
        if not card or not card.partner_id:
            raise UserError(_('This loyalty card has no customer.'))
        partner = card.partner_id
        number = partner.phone_sanitized or partner.phone
        if not number:
            raise UserError(_('%s has no mobile number: add it to the customer to send the OTP.', partner.name))
        last = self.sudo().search([('card_id', '=', card.id)], limit=1)
        if last and last.create_date > fields.Datetime.now() - timedelta(seconds=OTP_RESEND_SECONDS):
            raise UserError(_('An OTP was just sent. Please wait %s seconds before sending another.',
                              OTP_RESEND_SECONDS))
        code = ''.join(secrets.choice('0123456789') for _i in range(OTP_DIGITS))
        otp = self.sudo().create({
            'card_id': card.id,
            'phone': number,
            'code_hash': self._hash(card.id, code),
            'expires_at': fields.Datetime.now() + timedelta(minutes=OTP_VALID_MINUTES),
        })
        company = self.env.company.name
        body = _('%(code)s is your OTP to redeem %(company)s loyalty points. Valid for %(minutes)s minutes. '
                 'Do not share it with anyone except the cashier.',
                 code=code, company=company, minutes=OTP_VALID_MINUTES)
        test_mode = self.env['ir.config_parameter'].sudo().get_param(TEST_MODE_PARAM) == '1'
        sms = self.env['sms.sms'].sudo().create({'number': number, 'body': body, 'partner_id': partner.id})
        sms.send(unlink_failed=False, unlink_sent=False, raise_exception=False)
        if sms.state == 'error' and not test_mode:
            otp.write({'state': 'failed', 'sms_error': sms.failure_type or 'error'})
            raise UserError(_('The OTP SMS could not be sent (%s). Check the SMS credits or the mobile number.',
                              dict(sms._fields['failure_type'].selection).get(sms.failure_type, sms.failure_type)))
        result = {'phone': self._mask(number), 'minutes': OTP_VALID_MINUTES}
        if test_mode:
            _logger.info('Loyalty OTP test mode: %s for card %s', code, card.id)
            result['test_code'] = code
        return result

    @api.model
    def pos_verify_otp(self, card_id, code):
        """Check the code typed by the cashier. Returns {'ok': bool, 'message': str}."""
        self._check_pos_user()
        otp = self.sudo().search([('card_id', '=', card_id), ('state', '=', 'sent')], limit=1)
        if not otp:
            return {'ok': False, 'new_code': True, 'message': _('No OTP was sent for this card. Send a new one.')}
        if otp.expires_at < fields.Datetime.now():
            otp.state = 'failed'
            return {'ok': False, 'new_code': True, 'message': _('The OTP has expired. Send a new one.')}
        if otp.attempts >= OTP_MAX_ATTEMPTS:
            otp.state = 'failed'
            return {'ok': False, 'new_code': True, 'message': _('Too many wrong attempts. Send a new OTP.')}
        if not hmac.compare_digest(otp.code_hash, self._hash(card_id, (code or '').strip())):
            otp.attempts += 1
            left = OTP_MAX_ATTEMPTS - otp.attempts
            if not left:
                otp.state = 'failed'
                return {'ok': False, 'new_code': True, 'message': _('Too many wrong attempts. Send a new OTP.')}
            return {'ok': False, 'message': _('Wrong OTP. %s attempts left.', left)}
        otp.write({'state': 'verified', 'verified_at': fields.Datetime.now()})
        return {'ok': True, 'message': ''}

    @api.model
    def _verified_for(self, card):
        return self.sudo().search([
            ('card_id', '=', card.id), ('state', '=', 'verified'),
            ('verified_at', '>=', fields.Datetime.now() - timedelta(minutes=OTP_USE_MINUTES)),
        ], limit=1)
