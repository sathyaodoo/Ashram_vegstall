# -*- coding: utf-8 -*-
"""Sales Order controls (BRS 4.4 and 6.5).

* Price basis: Sales Price (price list) or MRP (GST included).
* Line discounts (Odoo's Disc.% field) above the company limit wait for a Sales Manager's approval before the order is confirmed.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

PRICE_BASES = [
    ('sales_price', 'Sales Price'),
    ('mrp', 'MRP'),
]

DISCOUNT_APPROVAL_STATES = [
    ('to_approve', 'Waiting Discount Approval'),
    ('approved', 'Discount Approved'),
]


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    price_basis = fields.Selection(
        PRICE_BASES, string='Price Basis', default='sales_price', required=True, tracking=True,
        help='Sales Price: the price list rate. MRP: each item at its MRP, GST included '
             '(items without an MRP keep the sales price).',
    )
    sales_discount_exceptions = fields.Text(
        string='Discounts To Approve', compute='_compute_sales_discount_exceptions',
        help='Line discounts (Disc.%) above the limit in Sales settings.',
    )
    discount_approval_state = fields.Selection(DISCOUNT_APPROVAL_STATES, string='Discount Approval',
                                               copy=False, readonly=True, tracking=True)
    discount_approved = fields.Text(string='Approved Discounts', copy=False, readonly=True)
    discount_approved_by_id = fields.Many2one('res.users', string='Discount Approved By',
                                              copy=False, readonly=True)
    sales_discount_needs_approval = fields.Boolean(compute='_compute_sales_discount_exceptions')

    @api.onchange('price_basis')
    def _onchange_price_basis(self):
        if self.state in ('draft', 'sent'):
            self._recompute_prices()

    @api.depends('company_id.sales_discount_limit', 'order_line.discount', 'order_line.product_id',
                 'discount_approved')
    def _compute_sales_discount_exceptions(self):
        for order in self:
            problems = order._sales_discount_problems()
            order.sales_discount_exceptions = '\n'.join(problems) if problems else False
            order.sales_discount_needs_approval = bool(problems) and \
                order.sales_discount_exceptions != order.discount_approved

    def _sales_discount_problems(self):
        self.ensure_one()
        limit = self.company_id.sales_discount_limit
        problems = []
        for line in self.order_line.filtered(lambda l: l.product_id and not l.display_type and l.discount):
            if line.discount > limit + 0.001:
                problems.append(_('%(item)s: %(discount)s%% discount (limit %(limit)s%%)',
                                  item=line.product_id.display_name, discount=round(line.discount, 2),
                                  limit=round(limit, 2)))
        return problems

    def action_confirm(self):
        for order in self:
            if order.sales_discount_needs_approval:
                raise UserError(_(
                    '%(order)s has discounts above the limit:\n%(problems)s\n\n'
                    'Request discount approval from a Sales Manager first.',
                    order=order.name, problems=order.sales_discount_exceptions))
        return super().action_confirm()

    def action_request_discount_approval(self):
        group = self.env.ref('sales_team.group_sale_manager')
        for order in self.filtered('sales_discount_needs_approval'):
            order.discount_approval_state = 'to_approve'
            managers = self.env['res.users'].sudo().search([
                ('all_group_ids', 'in', group.id), ('share', '=', False),
                ('company_ids', 'in', order.company_id.id),
            ], limit=5)
            for manager in managers:
                order.activity_schedule(
                    'mail.mail_activity_data_todo', user_id=manager.id,
                    summary=_('Approve discount: %s', order.name), note=order.sales_discount_exceptions)
        return True

    def action_approve_discount(self):
        if not self.env.user.has_group('sales_team.group_sale_manager'):
            raise UserError(_('Only a Sales Manager can approve discounts.'))
        prefix = _('Approve discount')
        for order in self.filtered('sales_discount_exceptions'):
            order.write({'discount_approval_state': 'approved',
                         'discount_approved': order.sales_discount_exceptions,
                         'discount_approved_by_id': self.env.uid})
            order.message_post(body=_('Discounts approved:\n%s', order.sales_discount_exceptions))
            order.activity_ids.filtered(lambda a: a.summary and a.summary.startswith(prefix)) \
                .action_feedback(feedback=_('Discount approved by %s', self.env.user.name))
        return True


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _sales_mrp_price(self):
        """The item's MRP (GST included) as this line's unit price, or None."""
        self.ensure_one()
        order = self.order_id
        if order.price_basis != 'mrp' or not self.product_id.supermarket_mrp:
            return None
        product = self.product_id
        mrp = product.uom_id._compute_price(product.supermarket_mrp, self.product_uom_id)
        company = self.company_id or self.env.company
        currency = order.currency_id or company.currency_id
        if currency != company.currency_id:
            mrp = company.currency_id._convert(mrp, currency, company, order.date_order or fields.Date.today())
        taxes = self.tax_ids.flatten_taxes_hierarchy()
        if not taxes or all(tax.price_include for tax in taxes):
            return mrp
        # Some tax is added on top of the price: take it out, so the
        # customer still pays the MRP.
        details = self.tax_ids._get_tax_details(mrp, 1.0, precision_rounding=currency.rounding,
                                                product=product, special_mode='total_included')
        included = sum(data['tax_amount'] for data in details['taxes_data'] if data['tax'].price_include)
        return currency.round(details['total_excluded'] + included)

    def _reset_price_unit(self):
        mrp = self._sales_mrp_price()
        if mrp is None:
            return super()._reset_price_unit()
        self.update({'price_unit': mrp, 'technical_price_unit': mrp})

    def _compute_discount(self):
        super()._compute_discount()
        for line in self:
            if line.order_id.price_basis == 'mrp' and line.product_id.supermarket_mrp:
                line.discount = 0.0
