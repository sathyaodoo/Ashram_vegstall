# -*- coding: utf-8 -*-
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain

from .fy_sequence import sequence_date
from .stores_indent import STORES_PURCHASE_PRODUCT_DOMAIN

PURCHASE_TYPES = [
    ('direct', 'Direct Purchase'),
    ('local', 'Local Purchase'),
]

#: The number states the purchase type, so each type counts on its own
#: sequence: {type: (sequence code, tag printed in the number)}.
#: BRS 5.2: every order is PO-YYYYMMDD-XXXX from the start, RFQ or not. The
#: 4-digit count runs on (it does not restart daily).
PO_SEQUENCE = 'stores.purchase.po'


class PurchaseOrder(models.Model):
    """Stores additions to the Purchase Order.

    Approval is the standard Odoo step: with "Purchase Order Approval" on, an
    order at or above the configured amount stops in To Approve until a
    Purchase Manager approves it. On top of that the approver can reject or
    send the order back for revision, and either has to carry a reason.
    """
    _inherit = 'purchase.order'

    purchase_type = fields.Selection(
        selection=PURCHASE_TYPES, string='Purchase Type', required=True,
        default='direct', tracking=True,
        help='Direct Purchase is a regular vendor order. Local Purchase is '
             'bought locally against a cash or credit bill, and its Bill Date '
             'is checked against the Purchase Order date.',
    )
    bill_date = fields.Date(
        string='Bill Date', tracking=True,
        help='Date printed on the vendor bill. Only used for a Local Purchase.',
    )
    bill_reason = fields.Text(
        string='Bill Date Reason',
        help='Why the Bill Date and the Purchase Order date differ.',
    )
    bill_image = fields.Binary(
        string='Bill Image', attachment=True,
        help='Scan or photograph of the supporting vendor bill.',
    )
    bill_image_filename = fields.Char(string='Bill Image Filename')
    bill_date_gap_days = fields.Integer(
        string='Bill Date Gap (days)', compute='_compute_bill_date_gap_days',
    )
    bill_justification_required = fields.Boolean(
        string='Justification Required',
        compute='_compute_bill_date_gap_days',
        help='True when the Bill Date gap exceeds the configured tolerance, '
             'so a Reason and a Bill Image become mandatory.',
    )

    indent_ids = fields.Many2many(
        comodel_name='stores.indent', string='Indents',
        compute='_compute_stores_indents',
        help='Indents whose lines this order covers.',
    )
    indent_count = fields.Integer(compute='_compute_stores_indents')
    department_ids = fields.Many2many(
        comodel_name='stock.location', string='Departments',
        relation='purchase_order_stores_department_rel',
        column1='order_id', column2='location_id',
        compute='_compute_department_ids', store=True, readonly=False,
        domain="[('is_stores_location', '=', True)]",
        help='Departments the goods are being bought for. Filled from the '
             'Indents behind the order lines; on an order raised without an '
             'Indent, pick them by hand.',
    )

    stores_approved_by_id = fields.Many2one(
        comodel_name='res.users', string='Approved By', copy=False,
        readonly=True, tracking=True,
    )
    stores_approved_on = fields.Date(string='Approved On', copy=False, readonly=True)
    stores_rejected_by_id = fields.Many2one(
        comodel_name='res.users', string='Rejected By', copy=False,
        readonly=True, tracking=True,
    )
    stores_rejected_on = fields.Date(string='Rejected On', copy=False, readonly=True)
    stores_reject_reason = fields.Text(
        string='Reason for Rejection', copy=False, readonly=True,
    )
    stores_revised_by_id = fields.Many2one(
        comodel_name='res.users', string='Revised By', copy=False,
        readonly=True, tracking=True,
    )
    stores_revised_on = fields.Date(string='Revised On', copy=False, readonly=True)
    stores_revise_reason = fields.Text(
        string='Reason for Revision', copy=False, readonly=True,
    )
    stores_revision_count = fields.Integer(
        string='Revisions', copy=False, readonly=True, default=0,
    )

    @api.depends('order_line.allocation_ids.indent_id')
    def _compute_stores_indents(self):
        for order in self:
            order.indent_ids = order.order_line.allocation_ids.indent_id
            order.indent_count = len(order.indent_ids)

    @api.depends('order_line.allocation_ids.indent_line_id.department_id')
    def _compute_department_ids(self):
        for order in self:
            departments = order.order_line.allocation_ids.indent_line_id.department_id
            # An order with no Indent behind it keeps what was picked by hand.
            if departments:
                order.department_ids = departments | order.department_ids

    @api.depends('bill_date', 'date_order', 'purchase_type', 'company_id')
    def _compute_bill_date_gap_days(self):
        for order in self:
            gap = 0
            required = False
            if order.purchase_type == 'local' and order.bill_date and order.date_order:
                gap = abs((order.bill_date - fields.Date.to_date(order.date_order)).days)
                required = gap > order._get_bill_date_tolerance_days()
            order.bill_date_gap_days = gap
            order.bill_justification_required = required

    def _get_bill_date_tolerance_days(self):
        param = self.env['ir.config_parameter'].sudo().get_param(
            'santhigiri_stores.bill_date_tolerance_days', '1',
        )
        try:
            return max(int(param), 0)
        except (TypeError, ValueError):
            return 1

    @api.constrains('purchase_type', 'bill_date', 'bill_reason', 'bill_image',
                    'date_order')
    def _check_local_purchase_bill(self):
        for order in self:
            if order.purchase_type != 'local':
                continue
            if not order.bill_date:
                raise ValidationError(_(
                    'A Local Purchase needs a Bill Date. Fill it in on '
                    '%(name)s.', name=order.name,
                ))
            if not order.bill_justification_required:
                continue
            missing = []
            if not (order.bill_reason or '').strip():
                missing.append(_('Reason'))
            if not order.bill_image:
                missing.append(_('Bill Image'))
            if missing:
                raise ValidationError(_(
                    'The Bill Date differs from the PO Date by %(gap)s days, '
                    'more than the %(tolerance)s day tolerance. Please '
                    'provide the %(missing)s on %(name)s.',
                    gap=order.bill_date_gap_days,
                    tolerance=order._get_bill_date_tolerance_days(),
                    missing=' & '.join(missing),
                    name=order.name,
                ))

    @api.onchange('purchase_type')
    def _onchange_purchase_type(self):
        if self.purchase_type == 'direct':
            self.bill_date = False
            self.bill_reason = False
            self.bill_image = False
            self.bill_image_filename = False
        elif not self.bill_date and self.date_order:
            self.bill_date = fields.Date.to_date(self.date_order)

    # ------------------------------------------------------------ numbering
    #
    # BRS 5.2: an order is numbered PO-20261102-0001 from its order date
    # when it is created, and keeps that number once confirmed.

    @api.model
    def _stores_number(self, code, date_value=None):
        return self.env['ir.sequence'].next_by_code(code, sequence_date=sequence_date(self, date_value))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') != 'New':
                continue
            company = vals.get('company_id') or self.env.company.id
            name = self.with_company(company)._stores_number(PO_SEQUENCE, vals.get('date_order'))
            if name:
                vals['name'] = name
        return super().create(vals_list)

    # ------------------------------------------- alternative RFQs (BRS P-03)
    def _stores_live_alternative_line(self, product, exclude=None):
        """The line still ordering ``product`` in one of the other
        alternatives: confirmed first, then any RFQ."""
        self.ensure_one()
        lines = ((self.alternative_po_ids - self).order_line - (exclude or self.env['purchase.order.line'])).filtered(
            lambda l: l.product_id == product and not l.display_type
            and l.state != 'cancel' and l.order_id.state != 'cancel'
            and not l.product_uom_id.is_zero(l.product_qty))
        return lines.sorted(lambda l: (l.order_id.state not in ('purchase', 'to approve'), l.id))[:1]

    def _stores_hand_over_allocations(self):
        """The Indents follow the vendor actually chosen: allocations on a
        cancelled or cleared (Choose) line move to the alternative still
        ordering that item, so the Indent is neither re-opened nor lost."""
        for order in self.filtered('purchase_group_id'):
            for line in order.order_line.filtered('allocation_ids'):
                target = order._stores_live_alternative_line(line.product_id)
                if target and target.order_id not in self:
                    line.allocation_ids.write({'purchase_line_id': target.id})

    def _stores_take_over_allocations(self):
        """Confirming an alternative: take the Indents of the other RFQs'
        lines for the items this order buys and they no longer do."""
        for order in self.filtered('purchase_group_id'):
            for line in order.order_line.filtered(
                    lambda l: not l.display_type and not l.product_uom_id.is_zero(l.product_qty)):
                others = (order.alternative_po_ids - order).order_line.filtered(
                    lambda l, p=line.product_id: l.product_id == p and l.allocation_ids
                    and (l.state == 'cancel' or l.product_uom_id.is_zero(l.product_qty)))
                others.allocation_ids.write({'purchase_line_id': line.id})

    # ----------------------------------------------------- approval workflow
    def button_confirm(self):
        # The Local Purchase check runs as a constraint too, but confirming is
        # where a missing Reason or Bill Image must never slip through.
        self.filtered(lambda o: o.state in ('draft', 'sent'))._check_local_purchase_bill()
        self._stores_take_over_allocations()
        result = super().button_confirm()
        for order in self.filtered(lambda o: o.state == 'to approve'):
            order.message_post(body=_('Submitted for approval.'))
        return result

    def button_approve(self, force=False):
        waiting = self.filtered(lambda o: o.state == 'to approve')
        waiting._check_local_purchase_bill()
        result = super().button_approve(force=force)
        approved = waiting.filtered(lambda o: o.state == 'purchase')
        if approved:
            approved.write({
                'stores_approved_by_id': self.env.user.id,
                'stores_approved_on': fields.Date.context_today(self),
            })
        return result

    def _clear_reason_trail(self):
        return {
            'stores_reject_reason': False,
            'stores_rejected_by_id': False,
            'stores_rejected_on': False,
            'stores_revise_reason': False,
            'stores_revised_by_id': False,
            'stores_revised_on': False,
        }

    def action_open_reject_wizard(self):
        self.ensure_one()
        if self.state != 'to approve':
            raise UserError(_('Only an order waiting for approval can be rejected.'))
        return self.env['stores.reason'].open_for(self, 'reject')

    def action_open_revise_wizard(self):
        self.ensure_one()
        if self.state != 'to approve':
            raise UserError(_(
                'Only an order waiting for approval can be sent back for '
                'revision.'
            ))
        return self.env['stores.reason'].open_for(self, 'revise')

    # The shared reason wizard calls these. Not named action_reject /
    # action_revise: other modules (the Hospital's PO approval) define a
    # purchase.order.action_reject of their own without a reason.
    def action_stores_reject(self, reason=None):
        return self._stores_send_back(reason, 'reject')

    def action_stores_revise(self, reason=None):
        return self._stores_send_back(reason, 'revise')

    def _stores_send_back(self, reason, mode):
        """To Approve -> RFQ, recording who sent it back and why."""
        if not self.env.user.has_group('purchase.group_purchase_manager'):
            raise UserError(_('Only a Purchase Manager can send an order back.'))
        for order in self:
            if order.state != 'to approve':
                raise UserError(_(
                    '%(name)s is not waiting for approval.', name=order.name,
                ))
        if not reason or not reason.strip():
            raise UserError(_('Enter a reason before continuing.'))
        reason = reason.strip()
        today = fields.Date.context_today(self)
        for order in self:
            values = order._clear_reason_trail()
            values['state'] = 'draft'
            if mode == 'reject':
                values.update({
                    'stores_reject_reason': reason,
                    'stores_rejected_by_id': self.env.user.id,
                    'stores_rejected_on': today,
                })
                body = _('Rejected and sent back to RFQ. Reason: %(reason)s', reason=reason)
            else:
                values.update({
                    'stores_revise_reason': reason,
                    'stores_revised_by_id': self.env.user.id,
                    'stores_revised_on': today,
                    'stores_revision_count': order.stores_revision_count + 1,
                })
                body = _('Sent back for revision. Reason: %(reason)s', reason=reason)
            order.write(values)
            order.message_post(body=body)
        return True

    def button_draft(self):
        result = super().button_draft()
        values = self._clear_reason_trail()
        values.update({'stores_approved_by_id': False, 'stores_approved_on': False})
        self.write(values)
        # The lines count as ordered again, so the Indents follow them back.
        self.order_line.allocation_ids.indent_id._stores_settle_after_order()
        return result

    def button_cancel(self):
        self._stores_hand_over_allocations()
        result = super().button_cancel()
        self.write({'stores_approved_by_id': False, 'stores_approved_on': False})
        self.order_line.allocation_ids.indent_id._stores_settle_after_order()
        return result

    # -------------------------------------------------------------- actions
    def action_stores_add_indent(self):
        """Pull approved Indent lines onto this RFQ."""
        self.ensure_one()
        if self.state not in ('draft', 'sent'):
            raise UserError(_(
                'Indents can only be added while the order is still an RFQ.'
            ))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Add Indents to %s', self.name),
            'res_model': 'stores.indent.make.po',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': self.id},
        }

    def action_print_comparative_statement(self):
        self.ensure_one()
        return self.env.ref('santhigiri_stores.action_report_comparative_statement').report_action(self)

    def _stores_comparison(self):
        """Rows per item, one column per vendor RFQ (this order and its
        alternatives), the lowest rate marked."""
        self.ensure_one()
        orders = (self | self.alternative_po_ids).filtered(lambda o: o.state != 'cancel').sorted('id')
        products = orders.order_line.filtered(lambda l: not l.display_type).product_id
        rows = []
        for product in products:
            cells = {}
            for order in orders:
                line = order.order_line.filtered(lambda l, p=product: l.product_id == p and not l.display_type)[:1]
                if line:
                    # Rates per the item's unit, so vendors quoting in other units compare.
                    rate = line.product_uom_id._compute_price(line.price_unit, product.uom_id)
                    cells[order.id] = {'line': line, 'rate': rate}
            best = min((c['rate'] for c in cells.values() if c['rate']), default=0.0)
            rows.append({'product': product, 'cells': cells, 'best': best})
        return {'orders': orders, 'rows': rows}

    def action_view_indents(self):
        self.ensure_one()
        action = {
            'type': 'ir.actions.act_window',
            'name': _('Indents'),
            'res_model': 'stores.indent',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.indent_ids.ids)],
        }
        if len(self.indent_ids) == 1:
            action.update({'view_mode': 'form', 'res_id': self.indent_ids.id})
        return action

    def _get_product_catalog_domain(self):
        return super()._get_product_catalog_domain() & Domain(STORES_PURCHASE_PRODUCT_DOMAIN)


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    # Goods bought here are received into the Main Store, so only items with
    # Track Inventory are offered - plus services. Menu items are left out.
    product_id = fields.Many2one(domain=STORES_PURCHASE_PRODUCT_DOMAIN)

    allocation_ids = fields.One2many(
        comodel_name='stores.indent.allocation', inverse_name='purchase_line_id',
        string='Indent Allocations', readonly=True, copy=False,
    )
    stores_indent_ids = fields.Many2many(
        comodel_name='stores.indent', string='Indents',
        compute='_compute_stores_indent_ids',
    )
    department_id = fields.Many2one(
        comodel_name='stock.location', string='Department',
        compute='_compute_stores_department', store=True,
        help='Department that asked for this item. Empty when the line covers '
             'several departments or was added straight to the order.',
    )
    hsn_code = fields.Char(
        related='product_id.l10n_in_hsn_code', string='HSN Code',
    )
    stores_pending_qty = fields.Float(
        string='Pending Qty', digits='Product Unit',
        compute='_compute_stores_pending_qty', store=True,
        help='Ordered quantity not yet received.',
    )

    @api.depends('allocation_ids.indent_id')
    def _compute_stores_indent_ids(self):
        for line in self:
            line.stores_indent_ids = line.allocation_ids.indent_id

    @api.depends('allocation_ids.indent_line_id.department_id', 'order_id.department_ids')
    def _compute_stores_department(self):
        for line in self:
            departments = line.allocation_ids.indent_line_id.department_id
            if not line.allocation_ids:
                # No Indent behind this line: the order answers for it, as
                # long as the order is not itself a mix.
                departments = line.order_id.department_ids
            line.department_id = departments if len(departments) == 1 else False

    @api.depends('product_qty', 'qty_received', 'order_id.state')
    def _compute_stores_pending_qty(self):
        for line in self:
            if line.order_id.state != 'purchase' or line.display_type:
                line.stores_pending_qty = 0.0
            else:
                line.stores_pending_qty = max(line.product_qty - line.qty_received, 0.0)

    def write(self, vals):
        if 'product_qty' in vals and not vals['product_qty']:
            self._stores_pass_to_alternative()
        result = super().write(vals)
        if {'product_qty', 'product_uom_id'} & set(vals):
            self._stores_fit_allocations()
        return result

    def unlink(self):
        # Through the ORM, so the Indents are re-settled - a database cascade
        # would delete the allocations silently.
        self.allocation_ids.unlink()
        return super().unlink()

    def _stores_pass_to_alternative(self):
        """A line cleared because another vendor's alternative was chosen
        ("Choose" on the comparison) passes its Indents to that line
        instead of dropping them."""
        for line in self.filtered(lambda l: l.allocation_ids and l.order_id.purchase_group_id):
            target = line.order_id._stores_live_alternative_line(line.product_id, exclude=self)
            if target:
                line.allocation_ids.write({'purchase_line_id': target.id})

    def _stores_fit_allocations(self):
        """Trim the allocations when an order line is cut below them.

        The most recent allocations give way first, so the Indent lines they
        came from show the quantity as pending again. Raising the quantity
        never touches the allocations: the extra is simply bought for stock.
        """
        for line in self.filtered('allocation_ids'):
            excess = sum(
                alloc.product_uom_id._compute_quantity(alloc.product_qty, line.product_uom_id)
                for alloc in line.allocation_ids
            ) - line.product_qty
            if line.product_uom_id.compare(excess, 0.0) <= 0:
                continue
            for alloc in line.allocation_ids.sorted('id', reverse=True):
                if line.product_uom_id.compare(excess, 0.0) <= 0:
                    break
                alloc_qty = alloc.product_uom_id._compute_quantity(
                    alloc.product_qty, line.product_uom_id,
                )
                if line.product_uom_id.compare(alloc_qty, excess) <= 0:
                    alloc.unlink()
                    excess -= alloc_qty
                else:
                    alloc.product_qty = line.product_uom_id._compute_quantity(
                        alloc_qty - excess, alloc.product_uom_id,
                    )
                    excess = 0.0
            line.order_id.message_post(body=Markup(_(
                'Quantity of %(product)s cut below what the Indents asked '
                'for; the balance is pending on the Indents again.'
            )) % {'product': line.product_id.display_name})
