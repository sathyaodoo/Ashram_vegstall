# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError

REASON_MODES = [
    ('reject', 'Reject'),
    ('revise', 'Revise'),
]

#: Documents this wizard can act on. Each exposes action_reject(reason=) and
#: action_revise(reason=), or action_stores_reject / action_stores_revise
#: where the plain names are taken by another module (Purchase Order).
REASON_MODELS = [
    ('stores.indent', 'Indent'),
    ('stores.requisition', 'Requisition'),
    ('purchase.order', 'Purchase Order'),
    ('stores.stock.count', 'Stock Count'),
]


class StoresReason(models.TransientModel):
    _name = 'stores.reason'
    _description = 'Reject or Revise Reason'

    #: Deliberately not readonly: the web client drops readonly values on save.
    res_model = fields.Selection(
        selection=REASON_MODELS, string='Document Type', required=True,
    )
    res_id = fields.Integer(string='Document ID', required=True)
    mode = fields.Selection(
        selection=REASON_MODES, string='Action', required=True, default='reject',
    )
    document_name = fields.Char(string='Document', compute='_compute_document')
    reason = fields.Text(
        string='Reason', required=True,
        help='Shown on the document and posted to its chatter, so whoever '
             'raised it knows what happened and why.',
    )

    @api.depends('res_model', 'res_id')
    def _compute_document(self):
        for wizard in self:
            record = wizard._get_record()
            wizard.document_name = record.display_name if record else ''

    def _get_record(self):
        self.ensure_one()
        if not self.res_model or not self.res_id:
            return None
        record = self.env[self.res_model].browse(self.res_id)
        return record if record.exists() else None

    @api.model
    def open_for(self, record, mode):
        """Return the act_window that opens this wizard for ``record``."""
        titles = {
            'reject': _('Reject %s', record.display_name),
            'revise': _('Revise %s', record.display_name),
        }
        return {
            'type': 'ir.actions.act_window',
            'name': titles[mode],
            'res_model': 'stores.reason',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_res_model': record._name,
                'default_res_id': record.id,
                'default_mode': mode,
            },
        }

    def action_confirm(self):
        self.ensure_one()
        if not (self.reason or '').strip():
            raise UserError(_('Enter a reason before continuing.'))
        record = self._get_record()
        if not record:
            raise UserError(_('The document this reason belongs to is gone.'))
        action = 'revise' if self.mode == 'revise' else 'reject'
        method = 'action_stores_%s' % action
        if not hasattr(record, method):
            method = 'action_%s' % action
        getattr(record, method)(reason=self.reason)
        return {'type': 'ir.actions.act_window_close'}
