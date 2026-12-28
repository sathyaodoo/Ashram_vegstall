# -*- coding: utf-8 -*-
"""Minimum stock alerts.

With each run of the Stores reordering job, Main Store items whose stock
is under their minimum are announced to the Purchase Officers and Store
Keepers, by email and inside Odoo (the Stores Alerts channel in Discuss, and
a To-Do on the draft Indent
the job raised for Auto Indent rules). The notice lists the stock, the
minimum and maximum, and the quantity to order to get back to the maximum
(less what is already on open Indents). Each item is announced once when
it drops under its minimum; it is announced again only after its stock was
back at the minimum.
"""
from markupsafe import Markup

from odoo import _, api, fields, models


class StockWarehouseOrderpoint(models.Model):
    _inherit = 'stock.warehouse.orderpoint'

    stores_low_alert_sent = fields.Boolean(
        string='Low Stock Alert Sent', copy=False, readonly=True,
        help='The under-minimum alert went out; cleared once the stock is back at the minimum.')

    @api.model
    def _cron_stores_create_indents(self):
        """Raise the Auto Indents, then announce the items under their minimum."""
        rules = self.search([('location_id.is_main_store', '=', True)])
        before = {indent.id for indent in self.env['stores.indent'].search([('state', '=', 'draft')])}
        result = super()._cron_stores_create_indents()
        raised = self.env['stores.indent'].search([('state', '=', 'draft'), ('id', 'not in', list(before))])
        for company in rules.company_id:
            rules.filtered(lambda op: op.company_id == company).with_company(company)._stores_low_stock_alert(
                raised.filtered(lambda i: i.company_id == company))
        return result

    def _stores_low_stock_users(self, company):
        groups = self.env.ref('santhigiri_stores.group_stores_purchase_officer') \
            | self.env.ref('santhigiri_stores.group_stores_keeper')
        return groups.sudo().all_user_ids.filtered(
            lambda u: u.active and not u.share and company in u.company_ids)

    def _stores_alert_channel(self, company, users):
        """The company's Stores Alerts channel, with the users as members."""
        if 'discuss.channel' not in self.env:
            return False
        Channel = self.env['discuss.channel'].sudo()
        name = _('Stores Alerts')
        channel = Channel.search([('name', '=', name), ('channel_type', '=', 'channel'),
                                  ('description', '=', company.name)], limit=1)
        if not channel:
            channel = Channel.create({'name': name, 'channel_type': 'channel', 'description': company.name,
                                      'group_public_id': self.env.ref('base.group_user').id})
        missing = users.partner_id - channel.channel_member_ids.partner_id
        if missing:
            channel._add_members(partners=missing)
        return channel

    def _stores_low_stock_alert(self, raised_indents):
        # Back at the minimum: the next drop is announced again.
        self.filtered(lambda op: op.stores_low_alert_sent and not op.stores_below_min).sudo().write(
            {'stores_low_alert_sent': False})
        new = self.filtered(lambda op: op.stores_below_min and not op.stores_low_alert_sent)
        if not new:
            return
        company = new.company_id[:1] or self.env.company
        indent_of = {}
        for indent in raised_indents:
            for line in indent.line_ids:
                indent_of[line.product_id.id] = indent
        rows = []
        for op in new.sorted(lambda o: o.product_id.display_name):
            uom = op.product_uom.name
            indent = indent_of.get(op.product_id.id)
            on_indents = op._stores_open_indent_qty()
            if indent:
                indent_line = indent.line_ids.filtered(lambda l: l.product_id == op.product_id)
                suggested = sum(indent_line.mapped('product_qty'))
                status = _('Draft Indent %s raised', indent.name)
            else:
                suggested = max(op.product_max_qty - op.qty_forecast - on_indents, 0.0)
                if suggested:
                    status = Markup('<b style="color:#c0392b;">%s</b>') % _('Needs an Indent')
                elif on_indents:
                    status = _('Already on an open Indent')
                else:
                    status = _('Already ordered (incoming)')
            rows.append(Markup(
                '<tr><td style="padding:2px 8px;">%s</td>'
                '<td style="padding:2px 8px;text-align:right;color:#c0392b;"><b>%s</b></td>'
                '<td style="padding:2px 8px;text-align:right;">%s</td>'
                '<td style="padding:2px 8px;text-align:right;">%s</td>'
                '<td style="padding:2px 8px;text-align:right;"><b>%s</b></td>'
                '<td style="padding:2px 8px;">%s</td></tr>') % (
                op.product_id.display_name,
                '%g %s' % (round(op.qty_on_hand, 3), uom), '%g' % op.product_min_qty,
                '%g' % op.product_max_qty, '%g %s' % (round(suggested, 3), uom) if suggested else '-',
                status))
        location = new.location_id[:1]
        summary = _('%(count)s items below minimum stock at %(store)s',
                    count=len(new), store=location.display_name)
        base = new[:1].get_base_url()
        body = Markup(
            '<p>%(intro)s</p>'
            '<table style="border-collapse:collapse;border:1px solid #ddd;">'
            '<tr style="background:#f3f3f3;"><th style="padding:2px 8px;text-align:left;">%(item)s</th>'
            '<th style="padding:2px 8px;">%(stock)s</th><th style="padding:2px 8px;">%(min)s</th>'
            '<th style="padding:2px 8px;">%(max)s</th><th style="padding:2px 8px;">%(order)s</th>'
            '<th style="padding:2px 8px;text-align:left;">%(status)s</th></tr>%(rows)s</table>'
            '<p>%(after)s</p>'
            '<p><a href="%(rules)s">%(rules_label)s</a>%(indents)s</p>'
        ) % {
            'intro': _('These items have dropped below their minimum stock level:'),
            'item': _('Item'), 'stock': _('In Stock'), 'min': _('Minimum'), 'max': _('Maximum'),
            'order': _('To Order (up to max)'), 'status': _('Indent'),
            'rows': Markup('').join(rows),
            'after': _('Submit the draft Indents for approval, or raise an Indent for the items that need one.'),
            'rules': '%s/odoo/action-santhigiri_stores.action_stores_reordering_rules' % base,
            'rules_label': _('Open Minimum Stock Levels'),
            'indents': Markup('').join(
                Markup(' &middot; <a href="%s/odoo/action-santhigiri_stores.action_stores_indent/%s">%s</a>')
                % (base, indent.id, self.env._('Open %s', indent.name)) for indent in raised_indents),
        }
        users = self._stores_low_stock_users(company)
        # By email.
        emails = [u.email_formatted for u in users if u.email]
        if emails:
            self.env['mail.mail'].sudo().create({
                'subject': summary,
                'body_html': body,
                'email_to': ','.join(emails),
                'email_from': company.email_formatted or self.env.user.email_formatted,
                'auto_delete': True,
            })
        # Inside Odoo: the Stores Alerts channel in Discuss, for everyone whatever their
        # notification setting (and with or without an email address).
        channel = self._stores_alert_channel(company, users)
        if channel:
            channel.message_post(body=Markup('<b>%s</b>') % summary + body,
                                 message_type='comment', subtype_xmlid='mail.mt_comment')
        # And a To-Do on each Indent raised, to review and submit it.
        todo = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        officers = self.env.ref('santhigiri_stores.group_stores_purchase_officer').sudo().all_user_ids.filtered(
            lambda u: u in users)
        Activity = self.env['mail.activity'].sudo().with_context(mail_activity_quick_update=True)
        model_id = self.env['ir.model']._get_id('stores.indent')
        for indent in raised_indents:
            for user in officers:
                Activity.create({
                    'res_model_id': model_id, 'res_id': indent.id,
                    'activity_type_id': todo.id if todo else False,
                    'summary': _('Stock below minimum: review and submit %s', indent.name),
                    'note': body, 'user_id': user.id,
                    'date_deadline': fields.Date.context_today(self),
                })
            indent.message_post(body=Markup('<b>%s</b>') % summary + body, subtype_xmlid='mail.mt_note')
        new.sudo().write({'stores_low_alert_sent': True})
