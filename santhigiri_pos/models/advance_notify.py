# -*- coding: utf-8 -*-
"""Advance order notices, by email and inside Odoo (a To-Do in Activities).

* when the order is booked;
* NOTIFY_DAYS_BEFORE days before delivery;
* on the delivery day (early morning).

They go to the POS managers of the company (email and To-Do) and to the
company's planning email addresses (email). Each notice goes once; a new
delivery date sends the reminders again.
"""
import logging
from datetime import datetime, time, timedelta

import pytz
from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.tools.misc import format_date, formatLang

_logger = logging.getLogger(__name__)

#: Days before the delivery day the reminder goes out.
NOTIFY_DAYS_BEFORE = 2

NOTIFY_STAGES = [
    ('booked', 'Booking'),
    ('before', '%s days before' % NOTIFY_DAYS_BEFORE),
    ('today', 'Delivery day'),
]


class ResCompany(models.Model):
    _inherit = 'res.company'

    advance_planning_email = fields.Char(
        string='Planning Email',
        help='Advance order notices also go to these addresses (separate several with commas).')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    advance_planning_email = fields.Char(related='company_id.advance_planning_email', readonly=False)


class PosAdvanceOrder(models.Model):
    _name = 'pos.advance.order'
    _inherit = ['pos.advance.order', 'mail.activity.mixin']

    notify_stage = fields.Selection(
        NOTIFY_STAGES, string='Last Notice', copy=False, readonly=True,
        help='Last notice sent for this order; cleared when the delivery date changes.')
    delivery_day = fields.Date(compute='_compute_delivery_day', string='Delivery Day')

    @api.model
    def _advance_tz(self):
        return pytz.timezone(self.env.user.tz or self.env.company.partner_id.tz or 'Asia/Kolkata')

    def _local_delivery(self):
        self.ensure_one()
        return pytz.utc.localize(self.delivery_date).astimezone(self._advance_tz())

    @api.depends('delivery_date')
    def _compute_delivery_day(self):
        for advance in self:
            advance.delivery_day = advance.delivery_date and advance._local_delivery().date()

    @api.model
    def _advance_today(self):
        return datetime.now(pytz.utc).astimezone(self._advance_tz()).date()

    def write(self, vals):
        if 'delivery_date' in vals and 'notify_stage' not in vals:
            changed = self.filtered(lambda a: fields.Datetime.to_string(a.delivery_date)
                                    != fields.Datetime.to_string(fields.Datetime.to_datetime(vals['delivery_date'])))
            res = super().write(vals)
            changed.filtered(lambda a: a.state == 'booked').sudo().write({'notify_stage': False})
            return res
        return super().write(vals)

    @api.model
    def _book_from_pos(self, order, data):
        advance = super()._book_from_pos(order, data)
        try:
            with self.env.cr.savepoint():
                advance._advance_notify('booked')
        except Exception:  # noqa: BLE001 - a notice must never block the bill
            _logger.exception('Advance order %s: booking notice failed', advance.name)
        return advance

    # ------------------------------------------------------------------

    @api.model
    def _cron_advance_reminders(self):
        today = self._advance_today()
        limit = today + timedelta(days=NOTIFY_DAYS_BEFORE + 1)
        limit_utc = self._advance_tz().localize(datetime.combine(limit, time.min)).astimezone(pytz.utc)
        advances = self.sudo().search([
            ('state', '=', 'booked'),
            ('delivery_date', '<', limit_utc.replace(tzinfo=None)),
        ])
        for advance in advances:
            day = advance._local_delivery().date()
            if day <= today:
                if advance.notify_stage != 'today':
                    advance._advance_notify('today')
            elif advance.notify_stage in (False, 'booked'):
                advance._advance_notify('before')

    def _advance_notify_users(self):
        self.ensure_one()
        group = self.env.ref('point_of_sale.group_pos_manager')
        return group.sudo().all_user_ids.filtered(
            lambda u: u.active and not u.share and self.company_id in u.company_ids)

    def _advance_notify(self, stage):
        """Send the notice of ``stage`` (booked / before / today) for one order."""
        self.ensure_one()
        advance = self.sudo().with_company(self.company_id)
        env = advance.env
        local = advance._local_delivery()
        day = local.date()
        today = advance._advance_today()
        when = '%s %s' % (format_date(env, day), local.strftime('%I:%M %p'))
        if stage == 'booked':
            summary = _('New advance order %(ref)s: %(customer)s, delivery %(when)s',
                        ref=advance.name, customer=advance.partner_id.name, when=when)
            intro = _('An advance order was booked.')
        elif stage == 'before':
            summary = _('Advance order %(ref)s due in %(days)s days (%(when)s)',
                        ref=advance.name, days=(day - today).days, when=when)
            intro = _('Reminder: this advance order is to be delivered on %s. Please plan the items.', when)
        else:
            summary = _('Advance order %(ref)s to deliver today, %(time)s',
                        ref=advance.name, time=local.strftime('%I:%M %p'))
            intro = _('This advance order is to be delivered today at %s.', local.strftime('%I:%M %p'))
            if day < today:
                summary = _('Advance order %(ref)s: delivery %(when)s missed',
                            ref=advance.name, when=when)
                intro = _('This advance order was due on %s and is not delivered yet.', when)

        money = lambda amount: formatLang(env, amount, currency_obj=advance.currency_id)  # noqa: E731
        rows = Markup('').join(
            Markup('<tr><td style="padding:2px 8px;">%s</td><td style="padding:2px 8px;text-align:right;">%s</td>'
                   '<td style="padding:2px 8px;">%s</td></tr>') % (
                line.product_id.display_name, '%g' % line.qty, line.note or '')
            for line in advance.line_ids)
        body = Markup(
            '<p>%(intro)s</p>'
            '<table style="border-collapse:collapse;">'
            '<tr><td style="padding:2px 8px;"><b>%(l_ref)s</b></td><td style="padding:2px 8px;">%(ref)s</td></tr>'
            '<tr><td style="padding:2px 8px;"><b>%(l_customer)s</b></td><td style="padding:2px 8px;">%(customer)s %(phone)s</td></tr>'
            '<tr><td style="padding:2px 8px;"><b>%(l_when)s</b></td><td style="padding:2px 8px;">%(when)s</td></tr>'
            '<tr><td style="padding:2px 8px;"><b>%(l_counter)s</b></td><td style="padding:2px 8px;">%(counter)s</td></tr>'
            '</table>'
            '<p style="margin-top:8px;"><b>%(l_items)s</b></p>'
            '<table style="border-collapse:collapse;border:1px solid #ddd;">'
            '<tr style="background:#f3f3f3;"><th style="padding:2px 8px;text-align:left;">%(l_item)s</th>'
            '<th style="padding:2px 8px;">%(l_qty)s</th><th style="padding:2px 8px;text-align:left;">%(l_note)s</th></tr>'
            '%(rows)s</table>'
            '<p>%(l_total)s %(total)s &middot; %(l_adv)s %(adv)s &middot; <b>%(l_bal)s %(bal)s</b></p>'
            '%(note)s'
        ) % {
            'intro': intro,
            'l_ref': _('Reference'), 'ref': advance.name,
            'l_customer': _('Customer'), 'customer': advance.partner_id.name,
            'phone': advance.phone or '',
            'l_when': _('Delivery'), 'when': when,
            'l_counter': _('Booked at'),
            'counter': ' / '.join(filter(None, [advance.config_id.name, advance.employee_id.name])) or '-',
            'l_items': _('Items'), 'l_item': _('Item'), 'l_qty': _('Qty'), 'l_note': _('Note'),
            'rows': rows,
            'l_total': _('Total'), 'total': money(advance.amount_total),
            'l_adv': _('Advance paid'), 'adv': money(advance.advance_amount),
            'l_bal': _('Balance'), 'bal': money(advance.balance),
            'note': Markup('<p><i>%s</i></p>') % advance.note if advance.note else '',
        }

        users = advance._advance_notify_users()
        # Inside Odoo: a To-Do for each POS manager, due on the delivery day.
        todo = env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        model_id = env['ir.model']._get_id('pos.advance.order')
        Activity = env['mail.activity'].with_context(mail_activity_quick_update=True)
        # The earlier To-Dos of this order are replaced by the newest one.
        env['mail.activity'].search([
            ('res_model', '=', 'pos.advance.order'), ('res_id', '=', advance.id),
            ('activity_type_id', '=', todo.id if todo else False),
        ]).unlink()
        for user in users:
            Activity.create({
                'res_model_id': model_id,
                'res_id': advance.id,
                'activity_type_id': todo.id if todo else False,
                'summary': summary,
                'note': body,
                'user_id': user.id,
                'date_deadline': day,
            })
        # By email: the managers and the planning addresses.
        emails = [u.email_formatted for u in users if u.email]
        planning = advance.company_id.advance_planning_email or ''
        emails += [e.strip() for e in planning.replace(';', ',').split(',') if e.strip()]
        emails = list(dict.fromkeys(emails))
        if emails:
            link = '%s/odoo/action-santhigiri_pos.pos_advance_order_action/%s' % (
                advance.get_base_url(), advance.id)
            env['mail.mail'].create({
                'subject': summary,
                'body_html': body + Markup('<p><a href="%s">%s</a></p>') % (link, _('Open %s', advance.name)),
                'email_to': ','.join(emails),
                'email_from': advance.company_id.email_formatted or env.user.email_formatted,
                'model': 'pos.advance.order',
                'res_id': advance.id,
                'auto_delete': True,
            })
        advance.message_post(body=Markup('<b>%s</b>') % escape(summary) + body, subtype_xmlid='mail.mt_note')
        advance.notify_stage = stage
        if stage == 'booked' and day <= today + timedelta(days=NOTIFY_DAYS_BEFORE):
            # Booked close to the day: this notice is the reminder too.
            advance.notify_stage = 'today' if day <= today else 'before'
        if stage == 'today' or (stage == 'booked' and day == today):
            advance._advance_tell_counters()

    def _advance_tell_counters(self):
        """Open POS counters of the company refresh their list of today's deliveries."""
        configs = self.env['pos.session'].sudo().search([
            ('state', '=', 'opened'), ('config_id.company_id', '=', self.company_id.id)]).config_id
        for config in configs:
            config._notify('SANTHIGIRI_ADVANCE_TODAY', {'ref': self.name})

    @api.model
    def pos_today(self, config_id):
        """Booked advance orders to deliver today (or late) at this counter's company."""
        config = self.env['pos.config'].browse(config_id)
        today = self._advance_today()
        end = self._advance_tz().localize(datetime.combine(today + timedelta(days=1), time.min))
        advances = self.search([
            ('state', '=', 'booked'), ('company_id', '=', config.company_id.id),
            ('delivery_date', '<', end.astimezone(pytz.utc).replace(tzinfo=None)),
        ])
        return [dict(advance._pos_vals(), late=advance._local_delivery().date() < today) for advance in advances]
