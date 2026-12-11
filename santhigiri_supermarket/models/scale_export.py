# -*- coding: utf-8 -*-
import base64
import os

from odoo import _, api, fields, models
from odoo.exceptions import UserError

#: The JHMA scale software loads a comma-separated text file, one item per
#: line (same file the old POS software uploaded):
#:   PLU, item code, barcode, name, rate, 1 = by weight / 2 = by piece,
#:   30, 2, GST x 100
#: e.g.  54,54,,TOMATO,42.00,1,30,2,0
#:       652,652,8902080304059,7 UP 750 ML- 40,50.00,2,30,2,4000
SCALE_FILE_FIXED = ('30', '2')


class SupermarketScaleExport(models.TransientModel):
    _name = 'supermarket.scale.export'
    _description = 'Export Items to the Weighing Scales'

    export_all = fields.Boolean(
        string='All Items',
        help='Send every item with a scale code, e.g. for a new or reset scale. '
             'Otherwise only the items changed since the last export.')
    changed_count = fields.Integer(compute='_compute_changed_count')
    folder = fields.Char(
        string='Save to Folder', default=lambda self: self.env.company.supermarket_scale_folder,
        help='Folder on the Odoo server (or a network folder it can reach, e.g. shared from the '
             'scale PC) where the file is saved as well. Empty: download only. Saved as soon as it is set: '
             'the next export opens with it, and it can be changed here at any time.')
    saved_path = fields.Char(readonly=True)
    file = fields.Binary(readonly=True, attachment=False)
    filename = fields.Char(readonly=True)
    item_count = fields.Integer(readonly=True)
    weighed_count = fields.Integer(readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        wizards = super().create(vals_list)
        if any('folder' in vals for vals in vals_list):
            wizards[-1:]._scale_remember_folder()
        return wizards

    def write(self, vals):
        result = super().write(vals)
        if 'folder' in vals:
            self[-1:]._scale_remember_folder()
        return result

    def _scale_folder(self):
        """The folder, checked: it must exist on the Odoo server and be writable."""
        folder = (self.folder or '').strip()
        if not folder:
            return ''
        folder = os.path.abspath(os.path.expanduser(folder))
        if not os.path.isdir(folder):
            raise UserError(_('The folder %s does not exist on the Odoo server.', folder))
        if not os.access(folder, os.W_OK):
            raise UserError(_('Odoo cannot write to the folder %s.', folder))
        return folder

    def _scale_remember_folder(self):
        """Kept on the company for every later export until changed here."""
        folder = self._scale_folder()
        company = self.env.company.sudo()
        if folder != (company.supermarket_scale_folder or ''):
            company.supermarket_scale_folder = folder or False

    def action_save_folder(self):
        """Save Folder button: the folder is saved with the form, show it again."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
            'view_mode': 'form', 'target': 'new', 'name': _('Export to Scale'),
        }

    def _scale_domain(self):
        return [('supermarket_plu', '!=', False), ('sale_ok', '=', True),
                ('company_id', 'in', [self.env.company.id, False])]

    def _compute_changed_count(self):
        count = self.env['product.template'].search_count(
            self._scale_domain() + [('supermarket_scale_changed', '=', True)])
        for wizard in self:
            wizard.changed_count = count

    def _scale_items(self):
        domain = self._scale_domain()
        if not self.export_all:
            domain += [('supermarket_scale_changed', '=', True)]
        return self.env['product.template'].search(domain, order='name')

    def _scale_line(self, template):
        plu = template.supermarket_plu
        weighed = template._supermarket_is_weighed()
        # Packed goods: their own barcode; weighed items: the scale prints its own.
        code = '' if weighed else (template.barcode or '')
        name = ' '.join((template.name or '').replace(',', ' ').split())
        name = name.encode('ascii', 'ignore').decode()
        taxes = template.taxes_id._filter_taxes_by_company(self.env.company)
        rate = taxes.compute_all(template.list_price, currency=template.currency_id,
                                 product=template.product_variant_id)['total_included'] \
            if taxes else template.list_price
        gst = sum(taxes.mapped('amount'))
        return ','.join([plu, plu, code, name, '%.2f' % rate, '1' if weighed else '2',
                         *SCALE_FILE_FIXED, str(int(round(gst * 100)))])

    def action_export(self):
        self.ensure_one()
        items = self._scale_items()
        if not items:
            raise UserError(_('No rate has changed since the last export. '
                              'Tick All Items to send every item to the scales.')
                            if not self.export_all else _('No item has a scale code (PLU) yet.'))
        folder = self._scale_folder()
        content = ''.join(self._scale_line(t) + '\r\n' for t in items)
        now = fields.Datetime.context_timestamp(self, fields.Datetime.now())
        self.write({
            'file': base64.b64encode(content.encode('ascii')),
            'filename': 'plu_%s.txt' % now.strftime('%Y%m%d %H%M%S'),
            'item_count': len(items),
            'weighed_count': len(items.filtered(lambda t: t._supermarket_is_weighed())),
        })
        if folder:
            path = os.path.join(folder, self.filename)
            with open(path, 'wb') as handle:
                handle.write(content.encode('ascii'))
            self.saved_path = path
        self._scale_remember_folder()
        # In the file: unmarked until they change again.
        items.write({'supermarket_scale_changed': False})
        return {
            'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
            'view_mode': 'form', 'target': 'new', 'name': _('Export to Scale'),
        }
