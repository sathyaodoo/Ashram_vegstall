# -*- coding: utf-8 -*-
"""Indent due date alerts: once a day, items on an Indent that still wait
for a Purchase Order and are due within ALERT_DAYS_BEFORE, or overdue, are
announced - by email and inside Odoo (a To-Do in the Activities menu) - to
the Purchase Officers and to whoever raised the Indent. Each line is
announced once when it becomes due soon and once when it becomes overdue."""
from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.tools.misc import format_date

#: Days before the due date the first alert goes out.
ALERT_DAYS_BEFORE = 2

#: Indent states whose items can still be ordered.
OPEN_STATES = ('submitted', 'approved', 'part_po')


class StoresIndentLine(models.Model):
    _inherit = 'stores.indent.line'

    due_alert_sent = fields.Selection(
        [('due_soon', 'Due Soon'), ('overdue', 'Overdue')],
        string='Due Alert Sent', copy=False, readonly=True,
        help='Last due date alert sent for this item; cleared when the due date changes.',
    )

    def write(self, vals):
        if 'date_required' in vals and 'due_alert_sent' not in vals:
            vals = dict(vals, due_alert_sent=False)
        return super().write(vals)


class StoresIndent(models.Model):
    _inherit = 'stores.indent'

    def _stores_due_alert_users(self):
        """Purchase Officers of the Indent's company, and who raised it."""
        self.ensure_one()
        group = self.env.ref('santhigiri_stores.group_stores_purchase_officer')
        users = group.sudo().all_user_ids.filtered(
            lambda u: u.active and not u.share and self.company_id in u.company_ids)
        if self.create_uid.active and not self.create_uid.share:
            users |= self.create_uid
        return users

    @api.model
    def _cron_stores_indent_due_alerts(self):
        today = fields.Date.context_today(self)
        soon = fields.Date.add(today, days=ALERT_DAYS_BEFORE)
        lines = self.env['stores.indent.line'].sudo().search([
            ('indent_id.state', 'in', OPEN_STATES),
            ('indent_id.active', '=', True),
            ('date_required', '!=', False),
            ('date_required', '<=', soon),
            ('pending_qty', '>', 0),
        ])
        todo = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        for indent, indent_lines in lines.grouped('indent_id').items():
            new = []
            for line in indent_lines:
                status = 'overdue' if line.date_required < today else 'due_soon'
                if line.due_alert_sent == status:
                    continue
                new.append((line, status))
            if not new:
                continue
            indent._stores_send_due_alert(new, todo)
            for line, status in new:
                line.due_alert_sent = status

    def _stores_send_due_alert(self, new, todo):
        self.ensure_one()
        indent = self.with_company(self.company_id)
        overdue = any(status == 'overdue' for _line, status in new)
        summary = (_('Overdue items on Indent %s', indent.name) if overdue
                   else _('Items due soon on Indent %s', indent.name))
        rows = Markup('').join(
            Markup('<li><b>%s</b>: %s %s pending, due %s%s</li>') % (
                line.product_id.display_name,
                ('%g' % line.pending_qty), line.product_uom_id.name,
                format_date(indent.env, line.date_required),
                Markup(' <span style="color:#c0392b;"><b>(%s)</b></span>') % indent.env._('overdue')
                if status == 'overdue' else '',
            )
            for line, status in new)
        body = Markup('<p>%s</p><ul>%s</ul><p>%s</p>') % (
            _('Indent %(name)s (%(dept)s) has items still waiting for a Purchase Order:',
              name=indent.name, dept=indent.department_id.display_name or '-'),
            rows,
            _('Please raise the Purchase Order or update the due date.'),
        )
        users = indent._stores_due_alert_users()
        # Inside Odoo: a To-Do for each person, on the Indent.
        model_id = self.env['ir.model']._get_id('stores.indent')
        # Quietly: the email below is the one notice sent by mail.
        Activity = self.env['mail.activity'].sudo().with_context(mail_activity_quick_update=True)
        for user in users:
            Activity.create({
                'res_model_id': model_id,
                'res_id': indent.id,
                'activity_type_id': todo.id if todo else False,
                'summary': summary,
                'note': body,
                'user_id': user.id,
                'date_deadline': min(line.date_required for line, _s in new),
            })
        # By email, to everyone with an address.
        emails = [u.email_formatted for u in users if u.email]
        if emails:
            link = '%s/odoo/action-santhigiri_stores.action_stores_indent/%s' % (
                indent.get_base_url(), indent.id)
            mail_body = body + Markup('<p><a href="%s">%s</a></p>') % (link, _('Open %s', indent.name))
            self.env['mail.mail'].sudo().create({
                'subject': summary,
                'body_html': mail_body,
                'email_to': ','.join(emails),
                'email_from': indent.company_id.email_formatted or self.env.user.email_formatted,
                'model': 'stores.indent',
                'res_id': indent.id,
                'auto_delete': True,
            })
        # On the Indent's history.
        indent.message_post(body=Markup('<b>%s</b>') % escape(summary) + body,
                            subtype_xmlid='mail.mt_note')
