# -*- coding: utf-8 -*-
"""Vendor and customer master (BRS 4.1, 4.2, 4.6)."""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

VENDOR_CATEGORIES = [
    ('vegetable', 'Vegetable / Fruit'),
    ('bakery', 'Bakery Raw Material'),
    ('fmcg', 'FMCG'),
    ('devotional', 'Devotional'),
    ('dairy', 'Dairy'),
    ('service', 'Service'),
    ('other', 'Other'),
]

VENDOR_STATUSES = [
    ('approved', 'Approved'),
    ('blocked', 'Blocked'),
]

CUSTOMER_TYPES = [
    ('walk_in', 'Walk-in'),
    ('registered', 'Registered'),
    ('institutional', 'Institutional'),
    ('staff', 'Staff'),
    ('ashram', 'Ashram Department'),
]

#: Customers buying on credit: a Sales Manager approves the record first.
CREDIT_CUSTOMER_TYPES = ('institutional', 'ashram')

CUSTOMER_APPROVALS = [
    ('to_approve', 'To Approve'),
    ('approved', 'Approved'),
]

RATINGS = [
    ('excellent', 'Excellent'),
    ('good', 'Good'),
    ('average', 'Average'),
    ('poor', 'Poor'),
]

#: Rate (%) from which each rating applies, best first.
QUALITY_BANDS = [(98, 'excellent'), (95, 'good'), (90, 'average')]
DELIVERY_BANDS = [(95, 'excellent'), (85, 'good'), (70, 'average')]

#: Receipts counted for the quality rating.
RATING_DAYS = 365


def _rating(rate, bands):
    if rate < 0:
        return False
    return next((rating for floor, rating in bands if rate >= floor), 'poor')


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # Audit history: these changes are logged on the contact.
    vat = fields.Char(tracking=True)
    email = fields.Char(tracking=True)
    phone = fields.Char(tracking=True)

    # ------------------------------------------------------------------
    # Vendor
    # ------------------------------------------------------------------
    vendor_category = fields.Selection(VENDOR_CATEGORIES, string='Vendor Category', tracking=True)
    vendor_delivery_schedule = fields.Char(
        string='Delivery Schedule', tracking=True,
        help='When this vendor delivers, e.g. "Mon / Thu, 7-9 AM".',
    )
    vendor_status = fields.Selection(
        VENDOR_STATUSES, string='Vendor Status', default='approved', tracking=True,
        help='A blocked vendor cannot be put on an RFQ or a Purchase Order.',
    )
    vendor_block_reason = fields.Char(string='Blocked Because', readonly=True, tracking=True)
    vendor_blocked_by_id = fields.Many2one('res.users', string='Blocked By', readonly=True)
    vendor_blocked_date = fields.Date(string='Blocked On', readonly=True)
    vendor_quality_rate = fields.Float(
        string='Accepted at Receipt (%)', compute='_compute_vendor_ratings', digits=(5, 1),
        help='Quantity accepted / (accepted + rejected) on the receipts of the last 12 months.',
    )
    vendor_quality_rating = fields.Selection(RATINGS, string='Quality Rating', compute='_compute_vendor_ratings')
    vendor_delivery_rating = fields.Selection(RATINGS, string='Delivery Rating', compute='_compute_vendor_ratings',
                                              help="From Odoo's on-time delivery rate (last 3 months).")
    vendor_service_rating = fields.Selection(
        RATINGS, string='Service Rating', tracking=True,
        help='Set by the purchase team: responsiveness, support, documents.',
    )
    vendor_price_count = fields.Integer(string='Purchase Prices', compute='_compute_vendor_counts')
    vendor_rejection_count = fields.Integer(string='Rejections', compute='_compute_vendor_counts')

    # ------------------------------------------------------------------
    # Customer
    # ------------------------------------------------------------------
    customer_type = fields.Selection(CUSTOMER_TYPES, string='Customer Type', tracking=True)
    customer_approval = fields.Selection(
        CUSTOMER_APPROVALS, string='Customer Approval', default='approved', tracking=True,
        help='Institutional and Ashram customers are approved by a Sales Manager '
             'before a Sales Order can be confirmed for them.',
    )
    customer_approved_by_id = fields.Many2one('res.users', string='Customer Approved By', readonly=True)

    # ------------------------------------------------------------------
    # Ratings and history
    # ------------------------------------------------------------------

    def _vendor_receipt_domain(self):
        self.ensure_one()
        return [('state', '=', 'done'), ('picking_code', '=', 'incoming'),
                ('picking_id.partner_id', 'child_of', self.commercial_partner_id.id)]

    def _compute_vendor_ratings(self):
        since = fields.Datetime.now() - timedelta(days=RATING_DAYS)
        Move = self.env['stock.move'].sudo()
        for partner in self:
            accepted = rejected = 0.0
            if partner.id and partner.supplier_rank:
                for move in Move.search(partner._vendor_receipt_domain() + [('date', '>=', since)]):
                    accepted += move.quantity
                    rejected += move.stores_rejected_qty
            received = accepted + rejected
            partner.vendor_quality_rate = accepted / received * 100 if received else -1
            partner.vendor_quality_rating = _rating(partner.vendor_quality_rate, QUALITY_BANDS)
            partner.vendor_delivery_rating = _rating(partner.on_time_rate, DELIVERY_BANDS)

    def _compute_vendor_counts(self):
        Line = self.env['purchase.order.line'].sudo()
        Move = self.env['stock.move'].sudo()
        for partner in self:
            if not partner.id or not partner.supplier_rank:
                partner.vendor_price_count = partner.vendor_rejection_count = 0
                continue
            partner.vendor_price_count = Line.search_count(partner._vendor_price_domain())
            partner.vendor_rejection_count = Move.search_count(partner._vendor_rejection_domain())

    def _vendor_price_domain(self):
        self.ensure_one()
        return [('order_id.partner_id', 'child_of', self.commercial_partner_id.id),
                ('order_id.state', 'in', ('purchase', 'done')), ('display_type', '=', False)]

    def _vendor_rejection_domain(self):
        self.ensure_one()
        return self._vendor_receipt_domain() + ['|', ('stores_rejected_qty', '>', 0), ('masters_short_qty', '>', 0)]

    def action_view_vendor_prices(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Price History - %s', self.display_name),
            'res_model': 'purchase.order.line', 'view_mode': 'list,pivot,graph',
            'views': [(self.env.ref('santhigiri_masters.view_masters_price_history_list').id, 'list'),
                      (False, 'pivot'), (False, 'graph')],
            'search_view_id': self.env.ref('santhigiri_masters.view_masters_price_history_search').id,
            'domain': self._vendor_price_domain(),
            'context': {'create': False, 'search_default_group_product': 1},
        }

    def action_view_vendor_rejections(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Rejection History - %s', self.display_name),
            'res_model': 'stock.move', 'view_mode': 'list',
            'views': [(self.env.ref('santhigiri_masters.view_masters_rejection_list').id, 'list')],
            'domain': self._vendor_rejection_domain(),
            'context': {'create': False},
        }

    # ------------------------------------------------------------------
    # Vendor status
    # ------------------------------------------------------------------

    def _check_purchase_manager(self):
        if not self.env.user.has_group('purchase.group_purchase_manager'):
            raise UserError(_('Only a Purchase Manager can block or unblock a vendor.'))

    def action_open_vendor_block(self):
        self.ensure_one()
        self._check_purchase_manager()
        return {
            'type': 'ir.actions.act_window', 'name': _('Block %s', self.display_name),
            'res_model': 'masters.vendor.block', 'view_mode': 'form', 'target': 'new',
            'context': {'default_partner_id': self.id},
        }

    def action_vendor_block(self, reason):
        self._check_purchase_manager()
        if not (reason or '').strip():
            raise UserError(_('Give the reason for blocking the vendor.'))
        self.commercial_partner_id.write({
            'vendor_status': 'blocked', 'vendor_block_reason': reason.strip(),
            'vendor_blocked_by_id': self.env.uid, 'vendor_blocked_date': fields.Date.context_today(self),
        })
        return True

    def action_vendor_unblock(self):
        self._check_purchase_manager()
        self.commercial_partner_id.write({
            'vendor_status': 'approved', 'vendor_block_reason': False,
            'vendor_blocked_by_id': False, 'vendor_blocked_date': False,
        })
        return True

    def _check_vendor_usable(self):
        """Raise if any of these vendors is blocked."""
        for partner in self.commercial_partner_id:
            if partner.vendor_status == 'blocked':
                raise UserError(_('%(vendor)s is blocked: %(reason)s',
                                  vendor=partner.display_name, reason=partner.vendor_block_reason))

    # ------------------------------------------------------------------
    # Customer approval
    # ------------------------------------------------------------------

    def _is_sales_manager(self):
        return self.env.user.has_group('sales_team.group_sale_manager')

    @api.model_create_multi
    def create(self, vals_list):
        if not self._is_sales_manager():
            for vals in vals_list:
                if vals.get('customer_type') in CREDIT_CUSTOMER_TYPES:
                    vals['customer_approval'] = 'to_approve'
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('customer_type') in CREDIT_CUSTOMER_TYPES and 'customer_approval' not in vals \
                and not self._is_sales_manager():
            becoming_credit = self.filtered(lambda p: p.customer_type not in CREDIT_CUSTOMER_TYPES)
            if becoming_credit:
                super(ResPartner, becoming_credit).write({'customer_approval': 'to_approve'})
        if 'customer_approval' in vals and not self.env.su and not self._is_sales_manager():
            raise UserError(_('Only a Sales Manager can approve a customer.'))
        if 'vendor_status' in vals and not self.env.su:
            self._check_purchase_manager()
        return super().write(vals)

    def action_customer_approve(self):
        if not self._is_sales_manager():
            raise UserError(_('Only a Sales Manager can approve a customer.'))
        self.write({'customer_approval': 'approved', 'customer_approved_by_id': self.env.uid})
        return True

    def _check_customer_approved(self):
        for partner in self.commercial_partner_id:
            if partner.customer_type in CREDIT_CUSTOMER_TYPES and partner.customer_approval != 'approved':
                raise UserError(_('%s is waiting for a Sales Manager to approve the customer.',
                                  partner.display_name))

    # ------------------------------------------------------------------
    # Duplicates
    # ------------------------------------------------------------------

    @api.model
    def _normalise_vat(self, vat):
        return (vat or '').replace(' ', '').upper()

    @api.constrains('vat')
    def _check_duplicate_vat(self):
        for partner in self.filtered('vat'):
            vat = self._normalise_vat(partner.vat)
            others = self.with_context(active_test=True).sudo().search([
                ('vat', '=ilike', vat), ('commercial_partner_id', '!=', partner.commercial_partner_id.id),
            ]).filtered(lambda p: self._normalise_vat(p.vat) == vat)
            if others:
                raise ValidationError(_('GSTIN %(vat)s is already used by %(other)s.',
                                        vat=partner.vat, other=others[0].commercial_partner_id.display_name))

    @api.onchange('name', 'phone')
    def _onchange_masters_duplicate(self):
        own = self._origin.commercial_partner_id.id or self._origin.id
        checks = []
        if self.name and len(self.name.strip()) > 2 and (self.is_company or not self.parent_id):
            checks.append((_('name'), [('name', '=ilike', self.name.strip())]))
        if self.phone:
            checks.append((_('phone number'), [('phone', '=', self.phone)]))
        for label, domain in checks:
            domain += [('id', '!=', own)] if own else []
            if own:
                domain.append(('commercial_partner_id', '!=', own))
            other = self.sudo().search(domain, limit=1)
            if other:
                return {'warning': {
                    'title': _('Possible duplicate'),
                    'message': _('%(other)s already has this %(what)s. Use that contact instead of creating a new one?',
                                 other=other.commercial_partner_id.display_name, what=label),
                }}
