# -*- coding: utf-8 -*-
import re

from odoo import _, api, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain

#: Digits compared to recognise a phone number (+91 / 0 prefixes ignored).
PHONE_DIGITS = 10


class ResPartner(models.Model):
    _inherit = 'res.partner'

    @api.model
    def _load_pos_data_domain(self, data, config):
        # The customers order types put on their orders (Swiggy, Zomato)
        # are always loaded, even when the POS loads only some customers.
        domain = super()._load_pos_data_domain(data, config)
        partners = config.available_preset_ids.kitchen_partner_id | config.default_preset_id.kitchen_partner_id
        if partners and domain is not False:
            domain = Domain.OR([domain, [('id', 'in', partners.ids)]])
        return domain

    # ------------------------------------------------------------------
    # Customer by phone number (restaurant counter)
    # ------------------------------------------------------------------

    @api.model
    def _kitchen_phone_key(self, phone):
        digits = re.sub(r'\D', '', phone or '')
        return digits[-PHONE_DIGITS:] if len(digits) >= PHONE_DIGITS else ''

    @api.model
    def _kitchen_find_by_phone(self, phone):
        key = self._kitchen_phone_key(phone)
        if not key:
            return self.browse()
        self.env['res.partner'].flush_model(['phone', 'active'])
        self.env.cr.execute(r"""
            SELECT id FROM res_partner
             WHERE active AND phone IS NOT NULL
               AND right(regexp_replace(phone, '\D', '', 'g'), %s) = %s
             ORDER BY id
        """, [PHONE_DIGITS, key])
        ids = [row[0] for row in self.env.cr.fetchall()]
        # Record rules (company) still apply.
        return self.search([('id', 'in', ids)], order='id', limit=1) if ids else self.browse()

    def _kitchen_points(self):
        """Points on the customer's loyalty cards, for the cashier."""
        self.ensure_one()
        if 'loyalty.card' not in self.env:
            return 0
        cards = self.env['loyalty.card'].sudo().search([
            ('partner_id', '=', self.id),
            ('program_id.program_type', '=', 'loyalty'),
            ('program_id.active', '=', True),
        ])
        return round(sum(cards.mapped('points')), 2)

    @api.model
    def kitchen_lookup_customer(self, phone):
        partner = self._kitchen_find_by_phone(phone)
        if not partner:
            return False
        return {'id': partner.id, 'name': partner.name, 'points': partner._kitchen_points()}

    @api.model
    def kitchen_find_or_create_customer(self, phone, name):
        """The customer with this phone number, registered if new.
        Returns the partner id."""
        partner = self._kitchen_find_by_phone(phone)
        if partner:
            return partner.id
        if not self._kitchen_phone_key(phone):
            raise UserError(_('Enter a 10-digit phone number.'))
        if not (name or '').strip():
            raise UserError(_('Enter the name of the new customer.'))
        # Cashiers may not create contacts in general; registering a counter
        # customer by phone (name, phone, type) is allowed to POS users.
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_('Only POS users register customers at the counter.'))
        vals = {'name': name.strip(), 'phone': phone.strip(), 'customer_rank': 1}
        if 'customer_type' in self._fields:
            vals['customer_type'] = 'registered'
        return self.sudo().create(vals).id
