# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError

#: The Supermarket warehouse and its stock, as a Stores department.
WAREHOUSE_CODE = 'SMKT'
DEPT_CODE = 'SMK'


class ResCompany(models.Model):
    _inherit = 'res.company'

    supermarket_scale_folder = fields.Char(
        string='Scale File Folder',
        help='Folder on the Odoo server where Export to Scale also saves the price file '
             '(e.g. a network folder shared from the scale PC).')

    def _supermarket_warehouse(self):
        self.ensure_one()
        return self.env['stock.warehouse'].sudo().search([
            ('code', '=', WAREHOUSE_CODE), ('company_id', '=', self.id),
        ], limit=1)

    def _supermarket_pos(self):
        self.ensure_one()
        return self.env['pos.config'].sudo().search([
            ('is_supermarket_pos', '=', True), ('company_id', '=', self.id),
        ], limit=1)

    def _supermarket_pos_category(self):
        """The POS section every Supermarket section sits under."""
        self.ensure_one()
        Category = self.env['pos.category'].sudo()
        return Category.search([('name', '=', 'Supermarket'), ('parent_id', '=', False)], limit=1) \
            or Category.create({'name': 'Supermarket'})

    def _supermarket_setup(self):
        """The Supermarket: its own warehouse (goods can be delivered there
        straight from a Purchase Order, or issued from the Main Store), and
        one billing counter selling from it.

        Safe to run again: only what is missing is created.
        """
        self.ensure_one()
        warehouse = self._supermarket_warehouse()
        if not warehouse:
            # An archived one keeps the code: bring it back rather than clash.
            warehouse = self.env['stock.warehouse'].sudo().with_context(active_test=False).search([
                ('code', '=', WAREHOUSE_CODE), ('company_id', '=', self.id), ('active', '=', False),
            ], limit=1)
            if warehouse:
                warehouse.action_unarchive()
            else:
                warehouse = self.env['stock.warehouse'].sudo().create({
                    'name': _('Supermarket'), 'code': WAREHOUSE_CODE, 'company_id': self.id,
                })

        # Its stock is a Stores department: Material Requisitions from the
        # Main Store, Expiry Dates and the Stock Dashboard cover it.
        stock = warehouse.lot_stock_id
        stock.write({
            'is_supermarket': True,
            'is_stores_location': True,
            'dept_code': DEPT_CODE,
            'stores_note': _('Supermarket shelves and store room'),
            # Nearest expiry sells first; items without expiry go first in, first out.
            'removal_strategy_id': self.env.ref('product_expiry.removal_fefo').id,
        })

        # Purchase Orders keep delivering to the Main Store unless the buyer
        # picks "Supermarket: Receipts" as Deliver To.
        main_receipts = self.env['stock.picking.type'].sudo().search([
            ('code', '=', 'incoming'), ('company_id', '=', self.id),
            ('warehouse_id', '!=', warehouse.id),
        ], order='sequence, id', limit=1)
        if main_receipts and warehouse.in_type_id.sequence <= main_receipts.sequence:
            warehouse.in_type_id.sequence = main_receipts.sequence + 1

        # The cashier only scans: batches go out by expiry, never asked for.
        warehouse.pos_type_id.write({'use_create_lots': False, 'use_existing_lots': False})

        # Each counter only shows its own sections: the Supermarket's sit
        # under one parent, which the other counters leave out.
        Config = self.env['pos.config'].sudo()
        section = self._supermarket_pos_category()
        Category = self.env['pos.category'].sudo()
        others = Category.search([]) - Category.search([('id', 'child_of', section.id)])
        for config in Config.search([('company_id', '=', self.id), ('limit_categories', '=', False),
                                     ('is_supermarket_pos', '=', False)]):
            config.write({'limit_categories': True, 'iface_available_categ_ids': [(6, 0, others.ids)]})

        config = self._supermarket_pos()
        if not config:
            config = Config.with_company(self).create({
                'name': _('Supermarket'),
                'company_id': self.id,
                'is_supermarket_pos': True,
                'module_pos_restaurant': False,
                'picking_type_id': warehouse.pos_type_id.id,
                'iface_tax_included': 'total',
                'limit_categories': True,
                'iface_available_categ_ids': [(6, 0, section.ids)],
                'payment_method_ids': [(6, 0, self._supermarket_payment_methods(Config).ids)],
                # Cashiers log in with their PIN; only managers change prices.
                'module_pos_hr': True,
                'restrict_price_control': True,
            })
        else:
            config.picking_type_id = warehouse.pos_type_id
        self.env['stock.lot']._supermarket_backfill_costs(self)
        return {'warehouse': warehouse, 'stock': stock, 'pos': config, 'section': section}

    def _supermarket_payment_methods(self, Config):
        """A cash drawer of its own (Odoo allows one cash method per
        counter) and the company's Card / UPI."""
        cash = Config.with_company(self)._create_cash_payment_method({
            'name': _('Cash Supermarket'), 'code': 'CSMK',
        })
        cash.name = _('Cash')
        bank = self.env['pos.payment.method'].sudo().search([
            ('company_id', '=', self.id), ('is_cash_count', '=', False),
            ('journal_id.type', '=', 'bank'), ('split_transactions', '=', False),
            ('journal_id.currency_id', 'in', [False, self.currency_id.id]),
        ])
        return cash | bank

    # ------------------------------------------------------------------
    # Supermarket app menus: the Supermarket's own records only
    # ------------------------------------------------------------------

    def _supermarket_action(self, xmlid, **overrides):
        action = self.env['ir.actions.act_window']._for_xml_id(xmlid)
        context = dict(self.env.context)
        context.update(overrides.pop('context', {}))
        action.update(overrides, context=context)
        return action

    def _supermarket_require(self):
        warehouse = self._supermarket_warehouse()
        if not warehouse:
            raise UserError(_('The Supermarket is not set up for %s: use Configuration > Set Up Supermarket.',
                              self.display_name))
        return warehouse

    def action_supermarket_purchase_orders(self):
        warehouse = self.env.company._supermarket_require()
        return self._supermarket_action(
            'purchase.purchase_rfq', name=_('Purchase Orders'),
            domain=[('picking_type_id', '=', warehouse.in_type_id.id)],
            context={'default_picking_type_id': warehouse.in_type_id.id})

    def action_supermarket_requisitions(self):
        warehouse = self.env.company._supermarket_require()
        return self._supermarket_action(
            'santhigiri_stores.action_stores_requisition', name=_('Requests from Main Store'),
            domain=[('department_id', '=', warehouse.lot_stock_id.id)],
            context={'default_department_id': warehouse.lot_stock_id.id})

    def action_supermarket_wastage(self):
        warehouse = self.env.company._supermarket_require()
        return self._supermarket_action(
            'santhigiri_stores.action_stores_wastage', name=_('Wastage'),
            domain=[('location_id', 'child_of', warehouse.lot_stock_id.id)],
            context={'default_location_id': warehouse.lot_stock_id.id})

    def action_supermarket_damage(self):
        warehouse = self.env.company._supermarket_require()
        return self._supermarket_action(
            'santhigiri_stores.action_stores_damage', name=_('Damage Reports'),
            domain=[('location_id', 'child_of', warehouse.lot_stock_id.id)],
            context={'default_location_id': warehouse.lot_stock_id.id})

    def action_supermarket_damage_analysis(self):
        warehouse = self.env.company._supermarket_require()
        return self._supermarket_action(
            'santhigiri_stores.action_stores_damage_analysis', name=_('Damage Analysis'),
            domain=[('state', '=', 'done'), ('location_id', 'child_of', warehouse.lot_stock_id.id)])

    def action_supermarket_stock_counts(self):
        warehouse = self.env.company._supermarket_require()
        return self._supermarket_action(
            'santhigiri_stores.action_stores_stock_count', name=_('Stock Counts'),
            domain=[('location_id', 'child_of', warehouse.lot_stock_id.id)],
            context={'default_location_id': warehouse.lot_stock_id.id})

    def action_supermarket_count_variance(self):
        warehouse = self.env.company._supermarket_require()
        return self._supermarket_action(
            'santhigiri_stores.action_stores_count_variance', name=_('Count Variance'),
            domain=[('state', '=', 'done'), ('difference_qty', '!=', 0),
                    ('count_location_id', 'child_of', warehouse.lot_stock_id.id)])

    def action_supermarket_promotions(self):
        config = self.env.company._supermarket_pos()
        if not config:
            self.env.company._supermarket_require()
        return self._supermarket_action(
            'loyalty.loyalty_program_discount_loyalty_action', name=_('Promotions'),
            domain=[('program_type', 'not in', ('gift_card', 'ewallet')), ('pos_config_ids', 'in', config.ids)],
            context={'default_pos_config_ids': [(6, 0, config.ids)], 'default_pos_ok': True})

    def action_supermarket_rates(self):
        section = self.env.company._supermarket_pos_category()
        sections = self.env['pos.category'].search([('id', 'child_of', section.id)])
        return {
            'type': 'ir.actions.act_window', 'name': _("Today's Rates"),
            'res_model': 'product.template', 'view_mode': 'list',
            'views': [(self.env.ref('santhigiri_supermarket.view_supermarket_rates_list').id, 'list')],
            'search_view_id': self.env.ref('santhigiri_supermarket.view_supermarket_rates_search').id,
            'domain': [('pos_categ_ids', 'in', sections.ids)],
            # The scales' items first: a rate changed on an item without a
            # scale code (e.g. Tally's '7 UP') never reaches the scales.
            'context': {'search_default_on_scale': 1},
        }

    def action_supermarket_rate_history(self):
        section = self.env.company._supermarket_pos_category()
        sections = self.env['pos.category'].search([('id', 'child_of', section.id)])
        return self._supermarket_action(
            'santhigiri_supermarket.action_supermarket_rate_history',
            domain=[('product_tmpl_id.pos_categ_ids', 'in', sections.ids)])

    def action_supermarket_batch_margin(self):
        warehouse = self.env.company._supermarket_require()
        return self.env['supermarket.batch.margin'].action_open_report(warehouse.lot_stock_id)

    def action_supermarket_items(self):
        section = self.env.company._supermarket_pos_category()
        sections = self.env['pos.category'].search([('id', 'child_of', section.id)])
        return self._supermarket_action(
            'product.product_template_action', name=_('Items'),
            domain=[('pos_categ_ids', 'in', sections.ids)],
            context={'default_available_in_pos': True, 'default_is_storable': True,
                     'default_pos_categ_ids': [(6, 0, sections[-1:].ids)]})

    def action_supermarket_sections(self):
        section = self.env.company._supermarket_pos_category()
        return self._supermarket_action(
            'point_of_sale.product_pos_category_action', name=_('Sections'),
            domain=[('parent_id', '=', section.id)], context={'default_parent_id': section.id})

    def action_supermarket_counter_settings(self):
        config = self.env.company._supermarket_pos()
        if not config:
            self.env.company._supermarket_require()
        return {
            'type': 'ir.actions.act_window', 'name': _('Counter Settings'),
            'res_model': 'pos.config', 'res_id': config.id, 'view_mode': 'form',
        }

    def action_supermarket_slow_moving(self):
        warehouse = self.env.company._supermarket_require()
        return self.env['stores.stock.movement'].action_open_report(warehouse.lot_stock_id)

    def action_supermarket_batch_audit(self):
        warehouse = self.env.company._supermarket_require()
        return self.env['stores.batch.audit'].action_open_report(warehouse.lot_stock_id)

    def action_supermarket_setup(self):
        """Menu entry: set the Supermarket up for the active company."""
        self.env.company._supermarket_setup()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _('Supermarket is set up for %s.', self.env.company.name),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
