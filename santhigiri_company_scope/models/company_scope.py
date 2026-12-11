# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    hide_institution_fields = fields.Boolean(
        string='Hide hospital / college fields',
        help='While this company is active, the forms leave out the Hospital and College '
             'fields, receipts skip the Hospital QC and Purchase Orders skip its approval levels.',
    )


class CompanyScopeMixin(models.AbstractModel):
    _name = 'santhigiri.company.scope.mixin'
    _description = 'Company Scope'

    hide_institution_fields = fields.Boolean(compute='_compute_hide_institution_fields')

    @api.depends_context('company')
    def _compute_hide_institution_fields(self):
        hide = self.env.company.hide_institution_fields
        for record in self:
            record.hide_institution_fields = hide


class ProductTemplate(models.Model):
    _name = 'product.template'
    _inherit = ['product.template', 'santhigiri.company.scope.mixin']


class ResPartner(models.Model):
    _name = 'res.partner'
    _inherit = ['res.partner', 'santhigiri.company.scope.mixin']


class HrEmployee(models.Model):
    _name = 'hr.employee'
    _inherit = ['hr.employee', 'santhigiri.company.scope.mixin']

    # The Hospital stores these on the employee without a group and outside
    # the public profile. Fetched along with any employee field, they make
    # Odoo refuse the read for users without HR rights - which stopped the
    # POS counters (cashier list) from loading. Read only when asked for.
    doctor = fields.Boolean(prefetch=False)
    consultancy_charge = fields.Monetary(prefetch=False)
    consultancy_type = fields.Selection(prefetch=False)
    time_avg = fields.Float(prefetch=False)
    pharmacy_id = fields.Many2one(prefetch=False)
    is_therapist = fields.Boolean(prefetch=False)
    is_rmo = fields.Boolean(prefetch=False)
    is_dietitian = fields.Boolean(prefetch=False)
    is_intern = fields.Boolean(prefetch=False)
    intern_id = fields.Many2one(prefetch=False)


class ResUsers(models.Model):
    _name = 'res.users'
    _inherit = ['res.users', 'santhigiri.company.scope.mixin']


class PurchaseOrder(models.Model):
    _name = 'purchase.order'
    _inherit = ['purchase.order', 'santhigiri.company.scope.mixin']

    def button_confirm(self):
        """The Hospital's button_confirm drops what the next step returns, so
        the "What about the alternative RFQs?" question of Purchase Agreements
        never showed and Confirm did nothing. Ask it here, before the Hospital."""
        if not self.env.context.get('skip_alternative_check'):
            open_alternatives = self.alternative_po_ids.filtered(
                lambda po: po.state in ('draft', 'sent', 'to approve') and po.id not in self.ids)
            if open_alternatives:
                return {
                    'name': _('What about the alternative Requests for Quotations?'),
                    'type': 'ir.actions.act_window',
                    'view_mode': 'form',
                    'res_model': 'purchase.requisition.alternative.warning',
                    'views': [(self.env.ref('purchase_requisition.purchase_requisition_alternative_warning_form').id,
                               'form')],
                    'target': 'new',
                    'context': dict(self.env.context, default_alternative_po_ids=open_alternatives.ids,
                                    default_po_ids=self.ids),
                }
        return super().button_confirm()

    @api.depends('amount_total', 'company_id')
    def _compute_required_level(self):
        """The Hospital's approval levels are not for this company."""
        scoped = self.filtered(lambda o: o.company_id.hide_institution_fields)
        scoped.required_approval_level_id = False
        super(PurchaseOrder, self - scoped)._compute_required_level()


class StockPicking(models.Model):
    _name = 'stock.picking'
    _inherit = ['stock.picking', 'santhigiri.company.scope.mixin']

    @api.model_create_multi
    def create(self, vals_list):
        pickings = super().create(vals_list)
        # The Hospital QC gate: not here (Stores records accepted / rejected qty).
        pickings.filtered(lambda p: p.company_id.hide_institution_fields and p.qc_required).qc_required = False
        return pickings
