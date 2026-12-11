# -*- coding: utf-8 -*-
from collections import defaultdict

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..models.stores_indent import VENDOR_DOMAIN


class StoresIndentMakePo(models.TransientModel):
    """Turn pending lines of approved Indents into one Purchase Order.

    The same item asked for by several departments goes on a single order
    line; each Indent line keeps an allocation saying how much of that order
    line is its own.
    """
    _name = 'stores.indent.make.po'
    _description = 'Create Purchase Order from Indents'

    #: Writable on purpose: picking an Indent here is what fills the line
    #: list, and the web client drops readonly values on save.
    indent_ids = fields.Many2many(
        comodel_name='stores.indent', string='Indents', required=True,
        domain="[('state', 'in', ('approved', 'part_po'))]",
        help='Approved Indents this Purchase Order is being raised for. Add '
             'or remove one and the line list follows.',
    )
    #: Set when opened from an existing RFQ, to append to it rather than
    #: raise a new order. Hidden in the view rather than readonly.
    order_id = fields.Many2one(
        comodel_name='purchase.order', string='Purchase Order',
        ondelete='cascade',
    )
    partner_id = fields.Many2one(
        comodel_name='res.partner', string='Vendor', required=True,
        check_company=False, domain=VENDOR_DOMAIN,
    )
    alternative_partner_ids = fields.Many2many(
        comodel_name='res.partner', string='Also Ask Quotes From',
        check_company=False, domain=VENDOR_DOMAIN,
        help='Each vendor gets an alternative RFQ for the same items. Compare '
             'them on the order (Alternatives tab, or print the Comparative '
             'Statement) and confirm the one you choose.',
    )
    purchase_type = fields.Selection(
        selection=[('direct', 'Direct Purchase'), ('local', 'Local Purchase')],
        string='Purchase Type', required=True, default='direct',
    )
    date_order = fields.Date(
        string='PO Date', required=True, default=fields.Date.context_today,
    )
    bill_date = fields.Date(
        string='Bill Date',
        help='Date on the vendor bill. Required for a Local Purchase.',
    )
    line_ids = fields.One2many(
        comodel_name='stores.indent.make.po.line', inverse_name='wizard_id',
        string='Lines',
    )
    selected_count = fields.Integer(
        string='On this Order', compute='_compute_line_summary',
    )
    unselected_count = fields.Integer(
        string='Left Out', compute='_compute_line_summary',
    )

    @api.depends('line_ids.selected')
    def _compute_line_summary(self):
        for wizard in self:
            selected = wizard.line_ids.filtered('selected')
            wizard.selected_count = len(selected)
            wizard.unselected_count = len(wizard.line_ids) - len(selected)

    @api.onchange('purchase_type', 'date_order')
    def _onchange_purchase_type(self):
        if self.purchase_type == 'local' and not self.bill_date:
            self.bill_date = self.date_order
        elif self.purchase_type == 'direct':
            self.bill_date = False

    @api.onchange('indent_ids')
    def _onchange_indent_ids(self):
        """Rebuild the line list, keeping ticks and quantities already made."""
        kept = {line.indent_line_id.id: line for line in self.line_ids if line.indent_line_id}
        self.line_ids = [fields.Command.clear()] + self._line_commands(self.indent_ids, kept)

    @api.model
    def _line_commands(self, indents, kept=None):
        """One create command per Indent line still waiting to be ordered."""
        kept = kept or {}
        commands = []
        for line in indents.line_ids:
            if line.product_uom_id.compare(line.pending_qty, 0.0) <= 0:
                continue
            previous = kept.get(line.id)
            commands.append(fields.Command.create({
                'indent_line_id': line.id,
                'product_qty': previous.product_qty if previous else line.pending_qty,
                # Left unticked on purpose: the buyer picks what goes on this
                # order rather than having to untick what does not.
                'selected': previous.selected if previous else False,
            }))
        return commands

    @api.model
    def default_get(self, fields_list):
        result = super().default_get(fields_list)
        order = self.env['purchase.order'].browse(
            self.env.context.get('default_order_id') or []
        ).exists()
        if order:
            result.update({
                'order_id': order.id,
                'partner_id': order.partner_id.id,
                'purchase_type': order.purchase_type,
                'date_order': fields.Date.to_date(order.date_order),
                'bill_date': order.bill_date,
            })
            return result

        if self.env.context.get('active_model') != 'stores.indent':
            return result
        indents = self.env['stores.indent'].browse(
            self.env.context.get('active_ids') or []
        ).exists()
        if not indents:
            return result
        result['indent_ids'] = [fields.Command.set(indents.ids)]
        # Also built by the onchange, but not every client run fires one on a
        # freshly defaulted record, and an empty list would be a dead wizard.
        result['line_ids'] = self._line_commands(indents)

        # Shortlist a vendor tagged with the categories on these Indents.
        categories = indents.line_ids.product_id.categ_id
        if categories:
            vendor = self.env['res.partner'].search([
                ('stores_category_ids', 'in', categories.ids),
            ], limit=1)
            if vendor:
                result.setdefault('partner_id', vendor.id)
        return result

    def action_select_all(self):
        self.ensure_one()
        self.line_ids.selected = True
        return self._reopen()

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'name': _('Create Purchase Order'),
        }

    def action_create_purchase_order(self):
        self.ensure_one()
        selected = self.line_ids.filtered('selected')
        if not selected:
            raise UserError(_('Tick at least one line to order.'))
        indents = selected.indent_line_id.indent_id
        if indents.filtered(lambda ind: ind.state not in ('approved', 'part_po')):
            raise UserError(_('Only approved Indents can go on a Purchase Order.'))
        if len(indents.company_id) > 1:
            raise UserError(_('A Purchase Order belongs to one company.'))

        order = self.order_id
        if order:
            if order.state not in ('draft', 'sent'):
                raise UserError(_(
                    'Indent lines can only be added while %(name)s is still '
                    'an RFQ.', name=order.name,
                ))
            if order.company_id != indents.company_id:
                raise UserError(_(
                    '%(name)s belongs to another company than the Indents.',
                    name=order.name,
                ))
            order.origin = self._extend_origin(order.origin, indents)
        else:
            order = self.env['purchase.order'].create({
                'partner_id': self.partner_id.id,
                'date_order': fields.Datetime.to_datetime(self.date_order),
                'purchase_type': self.purchase_type,
                'bill_date': self.bill_date if self.purchase_type == 'local' else False,
                'company_id': indents.company_id.id,
                'origin': ', '.join(indents.sorted('name').mapped('name')),
            })

        # Same item, one order line - whichever department asked for it.
        by_product = defaultdict(lambda: self.env['stores.indent.make.po.line'])
        for line in selected:
            by_product[line.product_id] |= line

        allocation_vals = []
        for product, lines in by_product.items():
            uom = lines[0].product_uom_id
            total = sum(
                line.product_uom_id._compute_quantity(line.product_qty, uom)
                for line in lines
            )
            order_line = order.order_line.filtered(
                lambda pol, p=product, u=uom: pol.product_id == p
                and pol.product_uom_id == u and not pol.display_type
            )[:1]
            if order_line:
                order_line.product_qty += total
            else:
                values = {
                    'order_id': order.id,
                    'product_id': product.id,
                    'product_qty': total,
                    'product_uom_id': uom.id,
                }
                distribution = self._analytic_distribution(lines, uom)
                if distribution:
                    values['analytic_distribution'] = distribution
                dates = [d for d in lines.mapped('indent_line_id.date_required') if d]
                if dates:
                    values['date_planned'] = fields.Datetime.to_datetime(min(dates))
                order_line = self.env['purchase.order.line'].create(values)
            allocation_vals += [{
                'indent_line_id': line.indent_line_id.id,
                'purchase_line_id': order_line.id,
                'product_qty': line.product_qty,
            } for line in lines]

        # Creating the allocations re-settles the Indents' states.
        self.env['stores.indent.allocation'].create(allocation_vals)
        self._post_indent_messages(order, selected)
        alternatives = self.alternative_partner_ids - self.partner_id
        if alternatives:
            self.env['purchase.requisition.create.alternative'].create({
                'origin_po_id': order.id, 'partner_ids': [fields.Command.set(alternatives.ids)],
                'copy_products': True,
            }).action_create_alternative()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Purchase Order'),
            'res_model': 'purchase.order',
            'view_mode': 'form',
            'res_id': order.id,
        }

    @api.model
    def _analytic_distribution(self, lines, uom):
        """Each Indent's cost centre, in proportion to what it asked for."""
        shares = defaultdict(float)
        for line in lines:
            account = line.indent_line_id.indent_id.analytic_account_id
            if account:
                shares[account.id] += line.product_uom_id._compute_quantity(line.product_qty, uom)
        total = sum(shares.values())
        return {str(account): round(qty / total * 100, 2) for account, qty in shares.items()} if total else {}

    @api.model
    def _extend_origin(self, origin, indents):
        """Add the Indent names the order does not already mention."""
        parts = [part.strip() for part in (origin or '').split(',') if part.strip()]
        for name in indents.sorted('name').mapped('name'):
            if name not in parts:
                parts.append(name)
        return ', '.join(parts)

    def _post_indent_messages(self, order, selected):
        """Tell each Indent what went on the order and what did not."""
        self.ensure_one()
        left_out = self.line_ids - selected
        for indent in selected.indent_line_id.indent_id:
            ordered = selected.filtered(lambda line, i=indent: line.indent_line_id.indent_id == i)
            body = Markup(_('Purchase Order %(po)s created for:<br/>%(lines)s')) % {
                'po': order._get_html_link(),
                'lines': self._as_markup_list(ordered),
            }
            pending = left_out.filtered(lambda line, i=indent: line.indent_line_id.indent_id == i)
            if pending:
                body += Markup(_('<br/><br/>Still to order:<br/>%(lines)s')) % {
                    'lines': self._as_markup_list(pending),
                }
            indent.message_post(body=body)

    def _as_markup_list(self, lines):
        return Markup('<br/>').join(
            '%s - %s %s' % (line.product_id.display_name, line.product_qty,
                            line.product_uom_id.name or '')
            for line in lines
        )


class StoresIndentMakePoLine(models.TransientModel):
    _name = 'stores.indent.make.po.line'
    _description = 'Create Purchase Order from Indents - Line'
    _order = 'wizard_id, indent_id, id'

    wizard_id = fields.Many2one(
        comodel_name='stores.indent.make.po', string='Wizard',
        required=True, ondelete='cascade',
    )
    # Not readonly at field level: the web client drops readonly values on
    # save. It is hidden in the view instead.
    indent_line_id = fields.Many2one(
        comodel_name='stores.indent.line', string='Indent Line',
        required=True, ondelete='cascade',
    )
    selected = fields.Boolean(string='Order', default=False)
    indent_id = fields.Many2one(
        related='indent_line_id.indent_id', string='Indent', store=True,
    )
    department_id = fields.Many2one(
        related='indent_line_id.department_id', string='Department',
    )
    product_id = fields.Many2one(
        related='indent_line_id.product_id', string='Item',
    )
    product_uom_id = fields.Many2one(
        related='indent_line_id.product_uom_id', string='Unit',
    )
    pending_qty = fields.Float(
        related='indent_line_id.pending_qty', string='Pending',
    )
    product_qty = fields.Float(
        string='Quantity', required=True, digits='Product Unit',
    )

    @api.constrains('product_qty')
    def _check_product_qty(self):
        for line in self.filtered('selected'):
            if line.product_qty <= 0:
                raise ValidationError(_(
                    'The quantity to order for %(product)s must be greater '
                    'than zero.', product=line.product_id.display_name,
                ))
            if line.product_uom_id.compare(line.product_qty, line.pending_qty) > 0:
                raise ValidationError(_(
                    'You cannot order %(qty)s of %(product)s on this Indent: '
                    'only %(pending)s is pending. Add any extra straight to '
                    'the Purchase Order.',
                    qty=line.product_qty, product=line.product_id.display_name,
                    pending=line.pending_qty,
                ))
