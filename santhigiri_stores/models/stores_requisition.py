# -*- coding: utf-8 -*-
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools.misc import format_date, formatLang

from .due_status import DUE_STATUS_SELECTION, compute_due_status
from .fy_sequence import next_number

REQUISITION_STATES = [
    ('draft', 'Draft'),
    ('submitted', 'Submitted'),
    ('approved', 'Approved'),
    ('part_issued', 'Partially Issued'),
    ('issued', 'Issued'),
    ('rejected', 'Rejected'),
    ('cancel', 'Cancelled'),
]

#: Indents in these states still mean the item is on its way.
OPEN_INDENT_STATES = ('draft', 'submitted', 'approved', 'part_po', 'po_created')


class StoresRequisition(models.Model):
    """Material Requisition Slip: a department asking the Main Store.

    What the Main Store holds is issued straight away by internal transfer.
    Whatever it cannot cover is turned into an Indent from here, and issued
    against this same requisition once the goods arrive.
    """
    _name = 'stores.requisition'
    _description = 'Material Requisition'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(
        string='Requisition Reference', required=True, copy=False,
        readonly=True, default=lambda self: _('New'), index=True,
    )
    date = fields.Date(
        string='Requisition Date', required=True, tracking=True,
        default=fields.Date.context_today,
    )
    department_id = fields.Many2one(
        comodel_name='stock.location', string='Department', required=True,
        tracking=True,
        domain="[('is_stores_location', '=', True), ('is_main_store', '=', False)]",
        help='Department the material is issued to.',
    )
    location_src_id = fields.Many2one(
        comodel_name='stock.location', string='Issued From', required=True,
        default=lambda self: self.env['stock.location']._get_main_store(
            raise_if_not_found=False,
        ),
        domain="[('is_stores_location', '=', True)]",
    )
    state = fields.Selection(
        selection=REQUISITION_STATES, string='Status', required=True,
        copy=False, default='draft', tracking=True, index=True,
    )
    notes = fields.Text(string='Notes')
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
    )
    approved_on = fields.Date(string='Approved On', copy=False, readonly=True)
    issued_by_id = fields.Many2one(
        comodel_name='res.users', string='Last Issued By', copy=False,
        readonly=True, tracking=True,
    )
    issued_on = fields.Date(string='Last Issued On', copy=False, readonly=True)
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
        comodel_name='stores.requisition.line', inverse_name='requisition_id',
        string='Requisition Lines', copy=True,
    )
    picking_ids = fields.One2many(
        comodel_name='stock.picking', inverse_name='stores_requisition_id',
        string='Transfers', readonly=True,
    )
    picking_count = fields.Integer(
        string='Transfer Count', compute='_compute_picking_count',
    )
    indent_ids = fields.One2many(
        comodel_name='stores.indent', inverse_name='requisition_id',
        string='Indents', readonly=True,
    )
    indent_count = fields.Integer(
        string='Indent Count', compute='_compute_indent_count',
    )
    has_shortfall = fields.Boolean(
        string='Has Shortfall', compute='_compute_has_shortfall',
        help='Some pending quantity is neither in the Main Store nor on an '
             'open Indent yet.',
    )
    company_id = fields.Many2one(
        comodel_name='res.company', string='Company', required=True,
        default=lambda self: self.env.company,
    )
    fully_issued = fields.Boolean(
        string='Fully Issued', compute='_compute_fully_issued', store=True,
    )
    open_request_warning = fields.Html(
        string='Already Requested', compute='_compute_open_request_warning',
        sanitize=False,
        help='Other requisitions of this department for the same items that '
             'are not fully issued yet.',
    )

    _name_company_uniq = models.Constraint(
        'unique(name, company_id)',
        'The Requisition reference must be unique per company.',
    )

    @api.depends('picking_ids')
    def _compute_picking_count(self):
        for requisition in self:
            requisition.picking_count = len(requisition.picking_ids)

    @api.depends('indent_ids')
    def _compute_indent_count(self):
        for requisition in self:
            requisition.indent_count = len(requisition.indent_ids)

    @api.depends('line_ids.shortfall_qty')
    def _compute_has_shortfall(self):
        for requisition in self:
            requisition.has_shortfall = any(
                line.shortfall_qty > 0 for line in requisition.line_ids
            )

    #: Requisitions in these states are still waiting for (part of) their items.
    OPEN_REQUEST_STATES = ('submitted', 'approved', 'part_issued')

    @api.depends('line_ids.product_id', 'department_id', 'company_id', 'state')
    def _compute_open_request_warning(self):
        """Warn when an item asked for here is still pending on another
        requisition of the same department: 10 kg requested, 5 kg issued,
        5 kg still to come."""
        Line = self.env['stores.requisition.line']
        for requisition in self:
            # Unsaved lines read as archived (their ``active`` follows the
            # requisition, not saved yet): count them too.
            products = requisition.with_context(active_test=False).line_ids.product_id
            if (not products or not requisition.department_id
                    or requisition.state in ('issued', 'rejected', 'cancel')):
                requisition.open_request_warning = False
                continue
            domain = [
                ('product_id', 'in', products.ids),
                ('department_id', '=', requisition.department_id.id),
                ('company_id', '=', requisition.company_id.id),
                ('state', 'in', self.OPEN_REQUEST_STATES),
                ('pending_qty', '>', 0),
            ]
            if requisition._origin.id:
                domain.append(('requisition_id', '!=', requisition._origin.id))
            others = Line.search(domain, order='product_id, id')
            if not others:
                requisition.open_request_warning = False
                continue
            state_names = dict(self._fields['state']._description_selection(self.env))
            rows = Markup('').join(
                Markup('<li><b>%s</b>: %s on <b>%s</b> (%s, %s): %s %s requested, '
                       '%s %s issued, <b>%s %s still to be issued</b></li>') % (
                    line.product_id.display_name,
                    _('already requested'),
                    line.requisition_id.name,
                    state_names.get(line.state, line.state),
                    format_date(self.env, line.requisition_id.date),
                    formatLang(self.env, line.requested_qty, dp='Product Unit'),
                    line.product_uom_id.name,
                    formatLang(self.env, line.issued_qty, dp='Product Unit'),
                    line.product_uom_id.name,
                    formatLang(self.env, line.pending_qty, dp='Product Unit'),
                    line.product_uom_id.name,
                )
                for line in others
            )
            requisition.open_request_warning = Markup(
                '<div class="fw-bold mb-1">%s</div><ul class="mb-0">%s</ul>'
            ) % (_('Already requested and not fully issued yet:'), rows)

    @api.depends('line_ids.requested_qty', 'line_ids.issued_qty')
    def _compute_fully_issued(self):
        for requisition in self:
            requisition.fully_issued = bool(requisition.line_ids) and all(
                line.product_uom_id.compare(line.issued_qty, line.requested_qty) >= 0
                for line in requisition.line_ids
            )

    @api.constrains('department_id', 'location_src_id')
    def _check_locations(self):
        for requisition in self:
            if requisition.department_id == requisition.location_src_id:
                raise ValidationError(_(
                    'The issuing location and the receiving department must '
                    'be different.'
                ))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                company_id = vals.get('company_id', self.env.company.id)
                vals['name'] = next_number(
                    self.with_company(company_id), 'stores.requisition', 'MR',
                    vals.get('date'),
                ) or _('New')
        return super().create(vals_list)

    def copy_data(self, default=None):
        default = dict(default or {}, name=_('New'))
        return super().copy_data(default)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        for requisition in self:
            if requisition.state in ('part_issued', 'issued'):
                raise UserError(_(
                    '%(name)s has already issued material. Cancel it instead '
                    'of deleting it.', name=requisition.name,
                ))

    # ------------------------------------------------------------- workflow
    def _clear_workflow_trail(self):
        return {
            'submitted_by_id': False,
            'submitted_on': False,
            'approved_by_id': False,
            'approved_on': False,
            'rejected_by_id': False,
            'rejected_on': False,
            'reject_reason': False,
            'revised_by_id': False,
            'revised_on': False,
            'revise_reason': False,
        }

    def action_submit(self):
        for requisition in self:
            if requisition.state != 'draft':
                raise UserError(_('Only a Draft requisition can be submitted.'))
            if not requisition.line_ids:
                raise UserError(_(
                    'Add at least one line before submitting %(name)s.',
                    name=requisition.name,
                ))
            requisition.line_ids._check_department_allows_product()
        self.write({
            'state': 'submitted',
            'submitted_by_id': self.env.user.id,
            'submitted_on': fields.Date.context_today(self),
        })
        return True

    def action_approve(self):
        for requisition in self:
            if requisition.state != 'submitted':
                raise UserError(_('Only a Submitted requisition can be approved.'))
        self.write({
            'state': 'approved',
            'approved_by_id': self.env.user.id,
            'approved_on': fields.Date.context_today(self),
        })
        return True

    def action_open_reject_wizard(self):
        self.ensure_one()
        if self.state != 'submitted':
            raise UserError(_(
                'Only a Submitted requisition can be rejected. %(name)s is '
                '%(state)s.',
                name=self.name, state=dict(REQUISITION_STATES).get(self.state),
            ))
        return self.env['stores.reason'].open_for(self, 'reject')

    def action_open_revise_wizard(self):
        self.ensure_one()
        if self.state not in ('submitted', 'approved', 'rejected'):
            raise UserError(_(
                'Only a Submitted, Approved or Rejected requisition can be '
                'revised. %(name)s is %(state)s.',
                name=self.name, state=dict(REQUISITION_STATES).get(self.state),
            ))
        return self.env['stores.reason'].open_for(self, 'revise')

    def action_reject(self, reason=None):
        for requisition in self:
            if requisition.state != 'submitted':
                raise UserError(_('Only a Submitted requisition can be rejected.'))
        if not reason or not reason.strip():
            raise UserError(_('Enter a reason before rejecting.'))
        reason = reason.strip()
        self.write({
            'state': 'rejected',
            'reject_reason': reason,
            'rejected_by_id': self.env.user.id,
            'rejected_on': fields.Date.context_today(self),
            'revise_reason': False,
        })
        for requisition in self:
            requisition.message_post(body=_('Rejected. Reason: %(reason)s', reason=reason))
        return True

    def action_revise(self, reason=None):
        """Send the requisition back to Draft for changes, recording why."""
        for requisition in self:
            if requisition.state not in ('submitted', 'approved', 'rejected'):
                raise UserError(_(
                    'Only a Submitted, Approved or Rejected requisition can '
                    'be revised. %(name)s is %(state)s.',
                    name=requisition.name,
                    state=dict(REQUISITION_STATES).get(requisition.state),
                ))
        if not reason or not reason.strip():
            raise UserError(_('Enter a reason before revising.'))
        reason = reason.strip()
        for requisition in self:
            was = dict(REQUISITION_STATES).get(requisition.state)
            values = requisition._clear_workflow_trail()
            values.update({
                'state': 'draft',
                'revise_reason': reason,
                'revised_by_id': self.env.user.id,
                'revised_on': fields.Date.context_today(requisition),
                'revision_count': requisition.revision_count + 1,
            })
            requisition.write(values)
            requisition.message_post(body=Markup(_(
                'Pulled back from <b>%(was)s</b> for revision. Reason: %(reason)s'
            )) % {'was': was, 'reason': reason})
        return True

    def action_cancel(self):
        for requisition in self:
            if requisition.state in ('part_issued', 'issued'):
                raise UserError(_(
                    '%(name)s has already issued material. Short-close it '
                    'instead.', name=requisition.name,
                ))
        self.write({'state': 'cancel'})
        return True

    def action_reset_draft(self):
        """Bring a cancelled requisition back so it can be reused."""
        for requisition in self:
            if requisition.state != 'cancel':
                raise UserError(_(
                    'Only a Cancelled requisition can be reset to Draft. '
                    '%(name)s is %(state)s - use Revise instead.',
                    name=requisition.name,
                    state=dict(REQUISITION_STATES).get(requisition.state),
                ))
        values = self._clear_workflow_trail()
        values['state'] = 'draft'
        self.write(values)
        return True

    def action_short_close(self):
        """Close the requisition on whatever has been issued so far."""
        for requisition in self:
            if requisition.state != 'part_issued':
                raise UserError(_(
                    'Only a Partially Issued requisition can be short-closed.'
                ))
            requisition.write({'state': 'issued'})
            requisition.message_post(body=_(
                'Short-closed. The pending balance will not be issued.'
            ))
        return True

    # ------------------------------------------------------------ shortfall
    def action_create_shortfall_indent(self):
        """Raise one Indent for what the Main Store cannot cover.

        Only the quantity that is neither on hand nor already on an open
        Indent from this requisition goes on it, so pressing the button twice
        does not order twice.
        """
        self.ensure_one()
        if self.state not in ('approved', 'part_issued'):
            raise UserError(_(
                'Approve %(name)s before raising an Indent for it.',
                name=self.name,
            ))
        # On-hand stock is not a dependency the cache can follow, and an
        # issue may have just gone out: read it fresh.
        self.line_ids.invalidate_recordset(['available_qty', 'indented_qty', 'shortfall_qty'])
        lines = self.line_ids.filtered(lambda line: line.shortfall_qty > 0)
        if not lines:
            raise UserError(_(
                'The Main Store can cover everything still pending on '
                '%(name)s, or it is already on an Indent.', name=self.name,
            ))
        indent = self.env['stores.indent'].create({
            'department_id': self.department_id.id,
            'requisition_id': self.id,
            'company_id': self.company_id.id,
            'notes': _('Shortfall of requisition %s', self.name),
            'purpose': _('Main Store cannot cover requisition %s', self.name),
            'line_ids': [
                fields.Command.create({
                    'product_id': line.product_id.id,
                    'product_uom_id': line.product_uom_id.id,
                    'product_qty': line.shortfall_qty,
                    'date_required': line.date_required,
                    'requisition_line_id': line.id,
                    'remarks': line.remarks,
                })
                for line in lines
            ],
        })
        self.message_post(body=Markup(_(
            'Indent %(indent)s raised for the shortfall.'
        )) % {'indent': indent._get_html_link()})
        return {
            'type': 'ir.actions.act_window',
            'name': _('Indent'),
            'res_model': 'stores.indent',
            'view_mode': 'form',
            'res_id': indent.id,
        }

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

    # ---------------------------------------------------------------- issue
    def action_open_issue_wizard(self):
        self.ensure_one()
        if self.state not in ('approved', 'part_issued'):
            raise UserError(_(
                'Approve %(name)s before issuing material.', name=self.name,
            ))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Issue Material'),
            'res_model': 'stores.requisition.issue',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_requisition_id': self.id},
        }

    def _issue_quantities(self, quantities):
        """Issue ``quantities`` = {line: qty} as one internal transfer."""
        self.ensure_one()
        to_issue = {
            line: qty for line, qty in quantities.items()
            if line.product_uom_id.compare(qty, 0.0) > 0
        }
        if not to_issue:
            raise UserError(_('Nothing to issue: every quantity is zero.'))

        picking_type = self.env['stock.picking.type']._stores_get_type(
            'issue', self.company_id,
        )
        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'origin': self.name,
            'location_id': self.location_src_id.id,
            'location_dest_id': self.department_id.id,
            'company_id': self.company_id.id,
            'stores_requisition_id': self.id,
            'move_ids': [
                fields.Command.create({
                    'product_id': line.product_id.id,
                    'product_uom': line.product_uom_id.id,
                    'product_uom_qty': qty,
                    'location_id': self.location_src_id.id,
                    'location_dest_id': self.department_id.id,
                    'stores_requisition_line_id': line.id,
                })
                for line, qty in to_issue.items()
            ],
        })
        picking.action_confirm()
        picking.action_assign()
        # Batch-tracked items go out of the batches reserved, oldest expiry
        # first; expired ones are never reserved, so they cannot be issued.
        short = picking.move_ids._stores_short_of_unexpired()
        if short:
            raise UserError(_(
                'Not enough usable stock in %(store)s:\n%(lines)s',
                store=self.location_src_id.display_name, lines='\n'.join(short),
            ))
        for move in picking.move_ids:
            if move.has_tracking == 'none':
                move.quantity = move.product_uom_qty
            move.picked = True
        picking.with_context(skip_backorder=True).button_validate()

        self.write({
            'issued_by_id': self.env.user.id,
            'issued_on': fields.Date.context_today(self),
            'state': 'issued' if self.fully_issued else 'part_issued',
        })
        return picking

    def action_view_pickings(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'stock.action_picking_tree_all'
        )
        if len(self.picking_ids) == 1:
            action.update({
                'view_mode': 'form',
                'views': [(False, 'form')],
                'res_id': self.picking_ids.id,
            })
        else:
            action['domain'] = [('id', 'in', self.picking_ids.ids)]
        return action


class StoresRequisitionLine(models.Model):
    _name = 'stores.requisition.line'
    _description = 'Material Requisition Line'
    _order = 'requisition_id, sequence, id'

    sequence = fields.Integer(string='Sequence', default=10)
    requisition_id = fields.Many2one(
        comodel_name='stores.requisition', string='Requisition',
        required=True, ondelete='cascade', index=True,
    )
    product_id = fields.Many2one(
        comodel_name='product.product', string='Item', required=True,
        domain="[('is_storable', '=', True)]",
    )
    allowed_uom_ids = fields.Many2many(
        comodel_name='uom.uom', compute='_compute_allowed_uom_ids',
    )
    product_uom_id = fields.Many2one(
        comodel_name='uom.uom', string='Unit', required=True,
        compute='_compute_product_uom_id', store=True, readonly=False,
        precompute=True, domain="[('id', 'in', allowed_uom_ids)]",
    )
    requested_qty = fields.Float(
        string='Requested Qty', required=True, default=1.0,
        digits='Product Unit',
    )
    move_ids = fields.One2many(
        comodel_name='stock.move', inverse_name='stores_requisition_line_id',
        string='Issue Moves', readonly=True,
    )
    issued_qty = fields.Float(
        string='Issued Qty', digits='Product Unit',
        compute='_compute_issued_qty', store=True,
        help='Done issues to the department, less anything returned against '
             'this requisition.',
    )
    pending_qty = fields.Float(
        string='Pending Qty', digits='Product Unit',
        compute='_compute_issued_qty', store=True,
    )
    available_qty = fields.Float(
        string='In Main Store', digits='Product Unit',
        compute='_compute_available_qty', compute_sudo=True,
        help='Quantity currently on hand in the issuing location.',
    )
    indent_line_ids = fields.One2many(
        comodel_name='stores.indent.line', inverse_name='requisition_line_id',
        string='Indent Lines', readonly=True,
    )
    indented_qty = fields.Float(
        string='On Indent', digits='Product Unit',
        compute='_compute_shortfall_qty', compute_sudo=True,
        help='Quantity already on an open Indent raised from this line.',
    )
    shortfall_qty = fields.Float(
        string='Shortfall', digits='Product Unit',
        compute='_compute_shortfall_qty', compute_sudo=True,
        help='Pending quantity the Main Store cannot cover and that is not on '
             'an Indent yet.',
    )
    date_required = fields.Date(string='Due Date')
    date_status = fields.Selection(
        selection=DUE_STATUS_SELECTION, string='Due Date Status',
        compute='_compute_date_status',
    )
    remarks = fields.Char(string='Remarks')
    active = fields.Boolean(related='requisition_id.active', store=True)
    state = fields.Selection(
        related='requisition_id.state', string='Status', store=True,
    )
    department_id = fields.Many2one(
        related='requisition_id.department_id', string='Department', store=True,
    )
    company_id = fields.Many2one(
        related='requisition_id.company_id', string='Company', store=True,
    )

    @api.depends('product_id')
    def _compute_allowed_uom_ids(self):
        for line in self:
            line.allowed_uom_ids = line.product_id.uom_id | line.product_id.uom_ids

    @api.depends('product_id')
    def _compute_product_uom_id(self):
        for line in self:
            if line.product_id and line.product_uom_id not in line.allowed_uom_ids:
                line.product_uom_id = line.product_id.uom_id

    @api.depends('requested_qty', 'product_uom_id',
                 'move_ids.state', 'move_ids.quantity', 'move_ids.product_uom')
    def _compute_issued_qty(self):
        for line in self:
            issued = 0.0
            department = line.requisition_id.department_id
            for move in line.move_ids.filtered(lambda m: m.state == 'done'):
                qty = move.product_uom._compute_quantity(
                    move.quantity, line.product_uom_id,
                )
                # A return moves stock out of the department again.
                issued += -qty if move.location_id == department else qty
            line.issued_qty = issued
            line.pending_qty = max(line.requested_qty - issued, 0.0)

    @api.depends('product_id', 'requisition_id.location_src_id')
    def _compute_available_qty(self):
        for line in self:
            location = line.requisition_id.location_src_id
            if not line.product_id or not location:
                line.available_qty = 0.0
                continue
            qty = line.product_id._stores_usable_qty(location)
            line.available_qty = line.product_id.uom_id._compute_quantity(
                qty, line.product_uom_id or line.product_id.uom_id,
            )

    @api.depends('pending_qty', 'available_qty',
                 'indent_line_ids.product_qty', 'indent_line_ids.state')
    def _compute_shortfall_qty(self):
        for line in self:
            indented = sum(
                il.product_uom_id._compute_quantity(il.product_qty, line.product_uom_id)
                for il in line.indent_line_ids
                if il.state in OPEN_INDENT_STATES
            )
            line.indented_qty = indented
            line.shortfall_qty = max(
                line.pending_qty - max(line.available_qty, 0.0) - indented, 0.0,
            )

    @api.depends('date_required')
    def _compute_date_status(self):
        compute_due_status(self)

    @api.constrains('requested_qty')
    def _check_requested_qty(self):
        for line in self:
            if line.requested_qty <= 0:
                raise ValidationError(_(
                    'The requested quantity for %(product)s must be greater '
                    'than zero.', product=line.product_id.display_name,
                ))

    def _check_department_allows_product(self):
        for line in self:
            department = line.requisition_id.department_id
            if not department._stores_allows_product(line.product_id):
                raise ValidationError(_(
                    '%(dept)s cannot request %(product)s: its category is not '
                    'among the department\'s allowed item categories.',
                    dept=department.display_name,
                    product=line.product_id.display_name,
                ))
