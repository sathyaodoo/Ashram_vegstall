# -*- coding: utf-8 -*-
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class StoresRequisitionIssue(models.TransientModel):
    _name = 'stores.requisition.issue'
    _description = 'Issue Material'

    requisition_id = fields.Many2one(
        comodel_name='stores.requisition', string='Requisition', required=True,
    )
    department_id = fields.Many2one(
        related='requisition_id.department_id', string='Department',
    )
    location_src_id = fields.Many2one(
        related='requisition_id.location_src_id', string='Issued From',
    )
    line_ids = fields.One2many(
        comodel_name='stores.requisition.issue.line', inverse_name='wizard_id',
        string='Lines',
    )

    @api.model
    def default_get(self, fields_list):
        result = super().default_get(fields_list)
        requisition = self.env['stores.requisition'].browse(
            result.get('requisition_id') or self.env.context.get('default_requisition_id')
        ).exists()
        if not requisition:
            return result
        lines = []
        for line in requisition.line_ids:
            if line.product_uom_id.compare(line.pending_qty, 0.0) <= 0:
                continue
            # Default to the pending quantity, capped by what is on hand.
            lines.append(fields.Command.create({
                'requisition_line_id': line.id,
                'issue_qty': min(line.pending_qty, max(line.available_qty, 0.0)),
            }))
        result['line_ids'] = lines
        return result

    def action_issue(self):
        self.ensure_one()
        quantities = {
            line.requisition_line_id: line.issue_qty
            for line in self.line_ids if line.issue_qty > 0
        }
        if not quantities:
            raise UserError(_('Enter a quantity to issue on at least one line.'))
        short = [
            line for line in self.line_ids
            if line.product_uom_id.compare(line.issue_qty, max(line.available_qty, 0.0)) > 0
        ]
        if short:
            raise UserError(_(
                'The Main Store does not hold enough of: %(items)s. Issue what '
                'is on hand and raise an Indent for the rest.',
                items=', '.join(line.product_id.display_name for line in short),
            ))
        picking = self.requisition_id._issue_quantities(quantities)
        self.requisition_id.message_post(body=Markup(_(
            'Material issued to %(dept)s through %(picking)s.'
        )) % {
            'dept': self.requisition_id.department_id.display_name,
            'picking': picking._get_html_link(),
        })
        return {'type': 'ir.actions.act_window_close'}


class StoresRequisitionIssueLine(models.TransientModel):
    _name = 'stores.requisition.issue.line'
    _description = 'Issue Material Line'

    wizard_id = fields.Many2one(
        comodel_name='stores.requisition.issue', string='Wizard', required=True,
        ondelete='cascade',
    )
    # Not readonly at field level: the web client drops readonly values on
    # save. It is hidden in the view instead.
    requisition_line_id = fields.Many2one(
        comodel_name='stores.requisition.line', string='Requisition Line',
        required=True, ondelete='cascade',
    )
    product_id = fields.Many2one(
        related='requisition_line_id.product_id', string='Item',
    )
    product_uom_id = fields.Many2one(
        related='requisition_line_id.product_uom_id', string='Unit',
    )
    requested_qty = fields.Float(
        related='requisition_line_id.requested_qty', string='Requested',
    )
    pending_qty = fields.Float(
        related='requisition_line_id.pending_qty', string='Pending',
    )
    available_qty = fields.Float(
        related='requisition_line_id.available_qty', string='In Store',
    )
    issue_qty = fields.Float(
        string='Issue Qty', digits='Product Unit', required=True,
    )

    @api.constrains('issue_qty')
    def _check_issue_qty(self):
        for line in self:
            if line.issue_qty < 0:
                raise ValidationError(_(
                    'The issued quantity for %(product)s cannot be negative.',
                    product=line.product_id.display_name,
                ))
            if line.product_uom_id.compare(line.issue_qty, line.pending_qty) > 0:
                raise ValidationError(_(
                    'You cannot issue %(issue)s of %(product)s: only '
                    '%(pending)s is still pending on this requisition.',
                    issue=line.issue_qty,
                    product=line.product_id.display_name,
                    pending=line.pending_qty,
                ))
