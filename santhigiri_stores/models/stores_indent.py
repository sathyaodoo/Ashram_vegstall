# -*- coding: utf-8 -*-
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .due_status import DUE_STATUS_SELECTION, compute_due_status
from .fy_sequence import next_number

INDENT_STATES = [
    ('draft', 'Draft'),
    ('submitted', 'Submitted'),
    ('approved', 'Approved'),
    ('part_po', 'Partial PO Created'),
    ('po_created', 'PO Created'),
    ('rejected', 'Rejected'),
    ('cancel', 'Cancelled'),
]

#: Product domain shared by the Indent line and the Purchase Order line:
#: purchasable, and either kept in stock or a service. Menu items and other
#: untracked goods are left out.
#: Contacts made from Stores > Vendors, or already ordered from, carry a
#: supplier rank; patients and other contacts do not.
VENDOR_DOMAIN = [('supplier_rank', '>', 0)]

STORES_PURCHASE_PRODUCT_DOMAIN = [
    ('purchase_ok', '=', True),
    '|', ('is_storable', '=', True), ('type', '=', 'service'),
]


class StoresIndent(models.Model):
    _name = 'stores.indent'
    _description = 'Stores Indent'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(
        string='Indent Reference', required=True, copy=False, readonly=True,
        default=lambda self: _('New'), index=True,
    )
    date = fields.Date(
        string='Indent Date', required=True, tracking=True,
        default=fields.Date.context_today,
    )
    department_id = fields.Many2one(
        comodel_name='stock.location', string='Department', required=True,
        tracking=True, domain="[('is_stores_location', '=', True)]",
        help='Department the goods are being bought for. The Main Store '
             'raises its own Indents to restock items under their minimum '
             'level.',
    )
    requisition_id = fields.Many2one(
        comodel_name='stores.requisition', string='Requisition',
        readonly=True, copy=False, index=True,
        help='Requisition whose shortfall this Indent was raised for.',
    )
    state = fields.Selection(
        selection=INDENT_STATES, string='Status', required=True, copy=False,
        default='draft', tracking=True, index=True,
    )
    notes = fields.Text(string='Notes')
    purpose = fields.Char(
        string='Reason', tracking=True,
        help='Why the items are needed (BRS P-01). Required to submit.',
    )
    analytic_account_id = fields.Many2one(
        'account.analytic.account', string='Cost Centre', tracking=True,
        compute='_compute_analytic_account_id', store=True, readonly=False,
        help="Budget / cost centre the purchase is charged to; the department's by default. "
             "It goes onto the Purchase Order lines.",
    )
    active = fields.Boolean(string='Active', default=True)

    prepared_by_id = fields.Many2one(
        comodel_name='res.users', string='Prepared By', copy=False,
        readonly=True, default=lambda self: self.env.user, tracking=True,
    )
    submitted_by_id = fields.Many2one(
        comodel_name='res.users', string='Submitted By', copy=False,
        readonly=True, tracking=True,
    )
    submitted_on = fields.Date(string='Submitted On', copy=False, readonly=True)
    approved_by_id = fields.Many2one(
        comodel_name='res.users', string='Approved By', copy=False,
        readonly=True, tracking=True,
        help='Whoever cleared the last approval step.',
    )
    approved_on = fields.Date(string='Approved On', copy=False, readonly=True)
    rejected_by_id = fields.Many2one(
        comodel_name='res.users', string='Rejected By', copy=False,
        readonly=True, tracking=True,
    )
    rejected_on = fields.Date(string='Rejected On', copy=False, readonly=True)
    reject_reason = fields.Text(
        string='Reason for Rejection', copy=False, readonly=True,
    )
    revised_by_id = fields.Many2one(
        comodel_name='res.users', string='Revised By', copy=False,
        readonly=True, tracking=True,
    )
    revised_on = fields.Date(string='Revised On', copy=False, readonly=True)
    revise_reason = fields.Text(
        string='Reason for Revision', copy=False, readonly=True,
    )
    revision_count = fields.Integer(
        string='Revisions', copy=False, readonly=True, default=0,
    )

    line_ids = fields.One2many(
        comodel_name='stores.indent.line', inverse_name='indent_id',
        string='Indent Lines', copy=True,
    )
    approval_ids = fields.One2many(
        comodel_name='stores.indent.approval', inverse_name='indent_id',
        string='Approval Steps', copy=False, readonly=True,
    )
    next_approval_id = fields.Many2one(
        comodel_name='stores.indent.approval', string='Waiting For',
        compute='_compute_next_approval',
    )
    can_approve = fields.Boolean(compute='_compute_next_approval')
    company_id = fields.Many2one(
        comodel_name='res.company', string='Company', required=True,
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(related='company_id.currency_id')
    amount_estimated = fields.Monetary(
        string='Estimated Value', compute='_compute_amount_estimated',
        store=True, currency_field='currency_id',
        help='Quantity times the current cost of each item. Drives which '
             'approval rules apply.',
    )
    purchase_order_ids = fields.Many2many(
        comodel_name='purchase.order',
        relation='stores_indent_purchase_order_rel',
        column1='indent_id', column2='order_id',
        string='Purchase Orders', readonly=True, copy=False,
    )
    purchase_order_count = fields.Integer(
        string='PO Count', compute='_compute_purchase_order_count',
    )

    _name_company_uniq = models.Constraint(
        'unique(name, company_id)',
        'The Indent reference must be unique per company.',
    )

    @api.depends('line_ids.estimated_cost')
    def _compute_amount_estimated(self):
        for indent in self:
            indent.amount_estimated = sum(indent.line_ids.mapped('estimated_cost'))

    @api.depends('purchase_order_ids')
    def _compute_purchase_order_count(self):
        for indent in self:
            indent.purchase_order_count = len(indent.purchase_order_ids)

    @api.depends('state', 'approval_ids.state')
    @api.depends_context('uid')
    def _compute_next_approval(self):
        for indent in self:
            step = indent._next_approval() if indent.state == 'submitted' else False
            indent.next_approval_id = step
            indent.can_approve = bool(step) and indent._may_approve(step)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                company_id = vals.get('company_id', self.env.company.id)
                vals['name'] = next_number(
                    self.with_company(company_id), 'stores.indent', 'IND',
                    vals.get('date'),
                ) or _('New')
        return super().create(vals_list)

    def copy_data(self, default=None):
        default = dict(default or {}, name=_('New'))
        return super().copy_data(default)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        for indent in self:
            if indent.state not in ('draft', 'cancel', 'rejected'):
                raise UserError(_(
                    'You can only delete an Indent that is Draft, Rejected or '
                    'Cancelled. %(name)s is %(state)s.',
                    name=indent.name,
                    state=dict(INDENT_STATES).get(indent.state),
                ))

    # ------------------------------------------------------------ approvals
    def _next_approval(self):
        self.ensure_one()
        return self.approval_ids.filtered(
            lambda step: step.state == 'pending'
        ).sorted(lambda step: (step.sequence, step.id))[:1]

    def _may_approve(self, step):
        """Whether the current user can clear ``step`` of this Indent."""
        self.ensure_one()
        user = self.env.user
        if user.has_group('santhigiri_stores.group_stores_manager'):
            return True
        if self.submitted_by_id == user:
            # Nobody approves their own request.
            return False
        return step.group_id in user.all_group_ids

    def _approval_trail_reset(self):
        return {
            'submitted_by_id': False,
            'submitted_on': False,
            'approved_by_id': False,
            'approved_on': False,
            'rejected_by_id': False,
            'rejected_on': False,
            'reject_reason': False,
        }

    # ------------------------------------------------------------- workflow
    @api.depends('department_id')
    def _compute_analytic_account_id(self):
        for indent in self:
            if indent.department_id.stores_analytic_account_id:
                indent.analytic_account_id = indent.department_id.stores_analytic_account_id

    def action_submit(self):
        for indent in self:
            if indent.state != 'draft':
                raise UserError(_('Only a Draft Indent can be submitted.'))
            if not (indent.purpose or '').strip():
                raise UserError(_('Give the reason for %(name)s before submitting.', name=indent.name))
            if not indent.line_ids:
                raise UserError(_(
                    'Add at least one line before submitting %(name)s.',
                    name=indent.name,
                ))
            indent.line_ids._check_department_allows_product()
            rules = self.env['stores.approval.rule']._rules_for(indent)
            if not rules:
                raise UserError(_(
                    'No approval rule applies to %(name)s. Ask the Stores '
                    'Manager to set one up under Stores > Configuration > '
                    'Approval Rules.', name=indent.name,
                ))
            indent.approval_ids.unlink()
            indent.write({
                'state': 'submitted',
                'submitted_by_id': self.env.user.id,
                'submitted_on': fields.Date.context_today(indent),
                'approval_ids': [
                    fields.Command.create({
                        'rule_id': rule.id,
                        'sequence': rule.sequence,
                        'group_id': rule.group_id.id,
                    })
                    for rule in rules
                ],
            })
        return True

    def action_approve(self):
        for indent in self:
            if indent.state != 'submitted':
                raise UserError(_('Only a Submitted Indent can be approved.'))
            step = indent._next_approval()
            if step and not indent._may_approve(step):
                if indent.submitted_by_id == self.env.user:
                    raise UserError(_(
                        'You submitted %(name)s, so someone else has to '
                        'approve it.', name=indent.name,
                    ))
                raise UserError(_(
                    '%(name)s is waiting for approval by %(group)s.',
                    name=indent.name, group=step.group_id.display_name,
                ))
            if step:
                step.write({
                    'state': 'approved',
                    'user_id': self.env.user.id,
                    'date': fields.Datetime.now(),
                })
            following = indent._next_approval()
            if following:
                indent.message_post(body=_(
                    '%(step)s approved. Now waiting for %(group)s.',
                    step=step.rule_id.name, group=following.group_id.display_name,
                ))
                continue
            indent.write({
                'state': 'approved',
                'approved_by_id': self.env.user.id,
                'approved_on': fields.Date.context_today(indent),
            })
        return True

    def action_open_reject_wizard(self):
        self.ensure_one()
        if self.state != 'submitted':
            raise UserError(_(
                'Only a Submitted Indent can be rejected. %(name)s is '
                '%(state)s.',
                name=self.name, state=dict(INDENT_STATES).get(self.state),
            ))
        step = self._next_approval()
        if step and not self._may_approve(step):
            raise UserError(_(
                'Only an approver of the current step can reject %(name)s.',
                name=self.name,
            ))
        return self.env['stores.reason'].open_for(self, 'reject')

    def action_open_revise_wizard(self):
        self.ensure_one()
        if self.state not in ('submitted', 'approved', 'rejected'):
            raise UserError(_(
                'Only a Submitted, Approved or Rejected Indent can be revised. '
                '%(name)s is %(state)s.',
                name=self.name, state=dict(INDENT_STATES).get(self.state),
            ))
        return self.env['stores.reason'].open_for(self, 'revise')

    def action_reject(self, reason=None):
        for indent in self:
            if indent.state != 'submitted':
                raise UserError(_(
                    'Only a Submitted Indent can be rejected. %(name)s is '
                    '%(state)s.',
                    name=indent.name, state=dict(INDENT_STATES).get(indent.state),
                ))
        if not reason or not reason.strip():
            raise UserError(_('Enter a reason before rejecting.'))
        reason = reason.strip()
        self.write({
            'state': 'rejected',
            'reject_reason': reason,
            'rejected_by_id': self.env.user.id,
            'rejected_on': fields.Date.context_today(self),
        })
        for indent in self:
            indent.message_post(body=_('Rejected. Reason: %(reason)s', reason=reason))
        return True

    def action_revise(self, reason=None):
        """Send the Indent back to Draft for changes, recording why."""
        for indent in self:
            if indent.state not in ('submitted', 'approved', 'rejected'):
                raise UserError(_(
                    'Only a Submitted, Approved or Rejected Indent can be '
                    'revised. %(name)s is %(state)s.',
                    name=indent.name, state=dict(INDENT_STATES).get(indent.state),
                ))
        if not reason or not reason.strip():
            raise UserError(_('Enter a reason before revising.'))
        reason = reason.strip()
        for indent in self:
            was = dict(INDENT_STATES).get(indent.state)
            values = indent._approval_trail_reset()
            values.update({
                'state': 'draft',
                'revise_reason': reason,
                'revised_by_id': self.env.user.id,
                'revised_on': fields.Date.context_today(indent),
                'revision_count': indent.revision_count + 1,
            })
            indent.approval_ids.unlink()
            indent.write(values)
            indent.message_post(body=Markup(_(
                'Pulled back from <b>%(was)s</b> for revision. Reason: %(reason)s'
            )) % {'was': was, 'reason': reason})
        return True

    def action_cancel(self):
        for indent in self:
            if indent.state in ('part_po', 'po_created'):
                raise UserError(_(
                    '%(name)s already has a Purchase Order. Cancel the '
                    'Purchase Order first.', name=indent.name,
                ))
        self.approval_ids.unlink()
        self.write({'state': 'cancel'})
        return True

    def action_reset_draft(self):
        for indent in self:
            if indent.state != 'cancel':
                raise UserError(_(
                    'Only a Cancelled Indent can be reset to Draft. %(name)s '
                    'is %(state)s - use Revise instead.',
                    name=indent.name, state=dict(INDENT_STATES).get(indent.state),
                ))
        values = self._approval_trail_reset()
        values.update({
            'state': 'draft',
            'revised_by_id': False,
            'revised_on': False,
            'revise_reason': False,
        })
        self.write(values)
        return True

    # -------------------------------------------------------------- actions
    def action_create_purchase_order(self):
        """Open the wizard that turns pending Indent lines into one order.

        Works on a single Indent from its form and on any number of them
        selected in the list, so several departments' approved requests can be
        placed with one vendor as a single Purchase Order.
        """
        if not self:
            raise UserError(_('Select at least one Indent.'))
        not_approved = self.filtered(
            lambda ind: ind.state not in ('approved', 'part_po')
        )
        if not_approved:
            raise UserError(_(
                'Only an Approved Indent, or one with a Partial PO already '
                'raised, can go on a Purchase Order. %(names)s is not.',
                names=', '.join(not_approved.mapped('name')),
            ))
        if len(self.company_id) > 1:
            raise UserError(_(
                'A Purchase Order belongs to one company. The Indents you '
                'selected span several.'
            ))
        indents = self.filtered(
            lambda ind: any(line.pending_qty > 0 for line in ind.line_ids)
        )
        if not indents:
            raise UserError(_(
                'Every line of %(names)s is already on a Purchase Order.',
                names=', '.join(self.mapped('name')),
            ))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Create Purchase Order'),
            'res_model': 'stores.indent.make.po',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'active_model': 'stores.indent',
                'active_ids': indents.ids,
            },
        }

    #: The three states that follow purely from how much has been ordered.
    #: Everything else is somebody's decision and is never touched here.
    STORES_ORDER_STATES = ('approved', 'part_po', 'po_created')

    def _stores_settle_after_order(self):
        """Put each Indent in the state its ordered quantities call for.

        Nothing ordered is Approved, part ordered is Partial PO Created, all
        ordered is PO Created. It runs whenever an allocation to a Purchase
        Order line appears, changes or goes away, so cancelling an order takes
        an Indent back rather than stranding it.
        """
        for indent in self.filtered(
            lambda ind: ind.state in self.STORES_ORDER_STATES and ind.line_ids
        ):
            lines = indent.line_ids
            if not any(line.ordered_qty > 0 for line in lines):
                state = 'approved'
            elif any(line.pending_qty > 0 for line in lines):
                state = 'part_po'
            else:
                state = 'po_created'
            orders = lines.allocation_ids.filtered(
                lambda alloc: alloc.purchase_line_id.state != 'cancel'
            ).purchase_line_id.order_id
            values = {}
            if state != indent.state:
                values['state'] = state
            if orders != indent.purchase_order_ids:
                values['purchase_order_ids'] = [fields.Command.set(orders.ids)]
            if values:
                # A buyer without Stores rights edits order lines too; the
                # Indent's state follows regardless.
                indent.sudo().write(values)

    def action_view_purchase_orders(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'purchase.purchase_rfq'
        )
        orders = self.purchase_order_ids
        if len(orders) == 1:
            action.update({
                'view_mode': 'form',
                'views': [(False, 'form')],
                'res_id': orders.id,
            })
        else:
            action['domain'] = [('id', 'in', orders.ids)]
        return action

    def action_view_requisition(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'stores.requisition',
            'view_mode': 'form',
            'res_id': self.requisition_id.id,
        }


class StoresIndentLine(models.Model):
    _name = 'stores.indent.line'
    _description = 'Stores Indent Line'
    _order = 'indent_id, sequence, id'

    sequence = fields.Integer(string='Sequence', default=10)
    indent_id = fields.Many2one(
        comodel_name='stores.indent', string='Indent', required=True,
        ondelete='cascade', index=True,
    )
    product_id = fields.Many2one(
        comodel_name='product.product', string='Item', required=True,
        domain=STORES_PURCHASE_PRODUCT_DOMAIN,
    )
    allowed_uom_ids = fields.Many2many(
        comodel_name='uom.uom', compute='_compute_allowed_uom_ids',
    )
    product_uom_id = fields.Many2one(
        comodel_name='uom.uom', string='Unit', required=True,
        compute='_compute_product_uom_id', store=True, readonly=False,
        precompute=True, domain="[('id', 'in', allowed_uom_ids)]",
    )
    product_qty = fields.Float(
        string='Quantity', required=True, default=1.0, digits='Product Unit',
    )
    currency_id = fields.Many2one(related='indent_id.currency_id')
    estimated_cost = fields.Monetary(
        string='Estimated Value', compute='_compute_estimated_cost',
        store=True, currency_field='currency_id',
    )
    date_required = fields.Date(string='Due Date')
    date_status = fields.Selection(
        selection=DUE_STATUS_SELECTION, string='Due Date Status',
        compute='_compute_date_status',
    )
    remarks = fields.Char(string='Remarks')
    active = fields.Boolean(related='indent_id.active', store=True)
    requisition_line_id = fields.Many2one(
        comodel_name='stores.requisition.line', string='Requisition Line',
        readonly=True, copy=False, index='btree_not_null',
        ondelete='set null',
    )

    allocation_ids = fields.One2many(
        comodel_name='stores.indent.allocation', inverse_name='indent_line_id',
        string='Ordered On', readonly=True, copy=False,
    )
    ordered_qty = fields.Float(
        string='Ordered Qty', digits='Product Unit',
        compute='_compute_ordered_qty', store=True,
    )
    pending_qty = fields.Float(
        string='Pending Qty', digits='Product Unit',
        compute='_compute_ordered_qty', store=True,
    )
    state = fields.Selection(related='indent_id.state', string='Status', store=True)
    department_id = fields.Many2one(
        related='indent_id.department_id', string='Department', store=True,
    )
    company_id = fields.Many2one(
        related='indent_id.company_id', string='Company', store=True,
    )

    @api.depends('product_id')
    def _compute_allowed_uom_ids(self):
        for line in self:
            product = line.product_id
            line.allowed_uom_ids = (
                product.uom_id | product.uom_ids | product.seller_ids.product_uom_id
            )

    @api.depends('product_id')
    def _compute_product_uom_id(self):
        for line in self:
            if line.product_id and line.product_uom_id not in line.allowed_uom_ids:
                line.product_uom_id = line.product_id.uom_id

    @api.depends('product_id', 'product_qty', 'product_uom_id')
    def _compute_estimated_cost(self):
        for line in self:
            if not line.product_id or not line.product_uom_id:
                line.estimated_cost = 0.0
                continue
            qty = line.product_uom_id._compute_quantity(
                line.product_qty, line.product_id.uom_id,
            )
            line.estimated_cost = qty * line.product_id.standard_price

    @api.depends('product_qty', 'product_uom_id',
                 'allocation_ids.product_qty',
                 'allocation_ids.purchase_line_id.state')
    def _compute_ordered_qty(self):
        for line in self:
            ordered = sum(
                alloc.product_qty for alloc in line.allocation_ids
                if alloc.purchase_line_id.state != 'cancel'
            )
            line.ordered_qty = ordered
            line.pending_qty = max(line.product_qty - ordered, 0.0)

    @api.depends('date_required')
    def _compute_date_status(self):
        compute_due_status(self)

    @api.constrains('product_qty')
    def _check_product_qty(self):
        for line in self:
            if line.product_qty <= 0:
                raise ValidationError(_(
                    'The quantity for %(product)s must be greater than zero.',
                    product=line.product_id.display_name,
                ))

    def _check_department_allows_product(self):
        for line in self:
            department = line.indent_id.department_id
            if not department._stores_allows_product(line.product_id):
                raise ValidationError(_(
                    '%(dept)s cannot request %(product)s: its category is not '
                    'among the department\'s allowed item categories.',
                    dept=department.display_name,
                    product=line.product_id.display_name,
                ))


class StoresIndentApproval(models.Model):
    """One approval step of a submitted Indent."""
    _name = 'stores.indent.approval'
    _description = 'Indent Approval Step'
    _order = 'indent_id, sequence, id'

    indent_id = fields.Many2one(
        comodel_name='stores.indent', string='Indent', required=True,
        ondelete='cascade', index=True,
    )
    rule_id = fields.Many2one(
        comodel_name='stores.approval.rule', string='Rule', required=True,
        ondelete='restrict',
    )
    sequence = fields.Integer(string='Level')
    group_id = fields.Many2one(
        comodel_name='res.groups', string='Approver Group', required=True,
    )
    state = fields.Selection(
        selection=[('pending', 'Pending'), ('approved', 'Approved')],
        string='Status', required=True, default='pending',
    )
    user_id = fields.Many2one(comodel_name='res.users', string='Approved By')
    date = fields.Datetime(string='Approved On')

    @api.depends('group_id')
    def _compute_display_name(self):
        # Read as "Waiting for approval by Purchase Officer".
        for step in self:
            step.display_name = step.group_id.name or step.rule_id.name


class StoresIndentAllocation(models.Model):
    """How much of an Indent line a Purchase Order line covers.

    One order line can carry the same item for several departments, so the
    link from Indent line to order line is many-to-many with a quantity on
    it, held in the Indent line's unit.
    """
    _name = 'stores.indent.allocation'
    _description = 'Indent Line Allocation to Purchase Order Line'
    _order = 'id'

    indent_line_id = fields.Many2one(
        comodel_name='stores.indent.line', string='Indent Line',
        required=True, ondelete='cascade', index=True,
    )
    purchase_line_id = fields.Many2one(
        comodel_name='purchase.order.line', string='Purchase Order Line',
        required=True, ondelete='cascade', index=True,
    )
    product_qty = fields.Float(
        string='Quantity', digits='Product Unit', required=True,
        help='Quantity of the Indent line, in its own unit, that the order '
             'line covers.',
    )
    indent_id = fields.Many2one(
        related='indent_line_id.indent_id', string='Indent', store=True,
    )
    department_id = fields.Many2one(
        related='indent_line_id.department_id', string='Department',
    )
    product_uom_id = fields.Many2one(
        related='indent_line_id.product_uom_id', string='Unit',
    )

    @api.model_create_multi
    def create(self, vals_list):
        allocations = super().create(vals_list)
        allocations.indent_id._stores_settle_after_order()
        return allocations

    def write(self, vals):
        indents = self.indent_id
        result = super().write(vals)
        (indents | self.indent_id)._stores_settle_after_order()
        return result

    def unlink(self):
        indents = self.indent_id
        result = super().unlink()
        indents.exists()._stores_settle_after_order()
        return result
