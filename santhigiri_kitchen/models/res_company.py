# -*- coding: utf-8 -*-
from collections import Counter

from odoo import _, models
from odoo.exceptions import UserError

#: Department codes (``stock.location.dept_code``) the Stores module uses.
KITCHEN_CODE = 'KIT'
JUICE_CODE = 'JUI'
READY_FOOD_CODE = 'RFD'


class ResCompany(models.Model):
    _inherit = 'res.company'

    def _kitchen_find_department(self, code):
        """The company's Stores department location carrying ``code``."""
        self.ensure_one()
        return self.env['stock.location'].sudo().search([
            ('dept_code', '=', code),
            ('usage', '=', 'internal'),
            ('company_id', '=', self.id),
        ], limit=1)

    def _kitchen_department_locations(self):
        """The departments that cook or prepare food (Kitchen, Juice)."""
        self.ensure_one()
        return self.env['stock.location'].sudo().search([
            ('kitchen_role', '=', 'preparation'),
            ('company_id', '=', self.id),
        ])

    def _kitchen_ready_location(self):
        self.ensure_one()
        return self.env['stock.location'].sudo().search([
            ('kitchen_role', '=', 'ready'),
            ('company_id', '=', self.id),
        ], limit=1)

    def _kitchen_leftover_location(self, role):
        """Where leftovers go at the day close: ``waste`` or ``ashram``.
        A virtual location, next to the inventory adjustment one, created
        on first use."""
        self.ensure_one()
        Location = self.env['stock.location'].sudo()
        location = Location.search([
            ('kitchen_role', '=', role),
            ('company_id', '=', self.id),
        ], limit=1)
        if not location:
            adjustment = Location.search([
                ('usage', '=', 'inventory'), ('company_id', '=', self.id),
            ], limit=1)
            location = Location.create({
                'name': _('Kitchen Wastage') if role == 'waste' else _('Ashram Consumption'),
                'usage': 'inventory',
                'location_id': adjustment.location_id.id,
                'company_id': self.id,
                'kitchen_role': role,
            })
        return location

    def _kitchen_department_for_station(self, station):
        """Where a dish of ``station`` (kitchen / juice) is prepared."""
        self.ensure_one()
        juice = station == 'juice' and self._kitchen_find_department(JUICE_CODE)
        return juice or self._kitchen_find_department(KITCHEN_CODE)

    def _kitchen_restaurant_type(self):
        self.ensure_one()
        return self.env['stock.picking.type'].sudo().search([
            ('is_kitchen_restaurant', '=', True),
            ('company_id', '=', self.id),
        ], limit=1)

    def _kitchen_cooking_type(self):
        self.ensure_one()
        return self.env['stock.picking.type'].sudo().search([
            ('is_kitchen_cooking', '=', True),
            ('company_id', '=', self.id),
        ], limit=1)

    def _kitchen_setup(self):
        """Add the kitchen to a company the Stores module has set up.

        Safe to run again: only what is missing is created.
        """
        self.ensure_one()
        Location = self.env['stock.location'].sudo()
        kitchen = self._kitchen_find_department(KITCHEN_CODE)
        if not kitchen:
            raise UserError(_(
                'No Kitchen department (code %(code)s) found for %(company)s. '
                'Set up the Stores departments first.',
                code=KITCHEN_CODE, company=self.display_name,
            ))
        juice = self._kitchen_find_department(JUICE_CODE)
        (kitchen | juice).filtered(lambda l: not l.kitchen_role).write({
            'kitchen_role': 'preparation',
        })

        # Next to the departments, so cooked food still counts as
        # warehouse stock in valuation and reports.
        ready = self._kitchen_ready_location()
        if not ready:
            ready = Location.create({
                'name': _('Ready Food'),
                'usage': 'internal',
                'location_id': kitchen.location_id.id,
                'company_id': self.id,
                'dept_code': READY_FOOD_CODE,
                'kitchen_role': 'ready',
                'stores_note': _('Cooked dishes waiting to be sold'),
            })

        cooking_type = self._kitchen_cooking_type()
        if not cooking_type:
            warehouse = kitchen.warehouse_id or self.env['stock.warehouse'].sudo().search(
                [('company_id', '=', self.id)], limit=1)
            cooking_type = self.env['stock.picking.type'].sudo().create({
                'name': _('Cooking'),
                'code': 'mrp_operation',
                'sequence_code': 'COOK',
                'warehouse_id': warehouse.id,
                'company_id': self.id,
                'default_location_src_id': kitchen.id,
                'default_location_dest_id': ready.id,
                'is_kitchen_cooking': True,
            })

        # Table sales leave from Ready Food. A Made to Order dish has no
        # stock: its Kit sends each ingredient from the dish's station.
        restaurant_type = self._kitchen_restaurant_type()
        if not restaurant_type:
            warehouse = cooking_type.warehouse_id
            restaurant_type = self.env['stock.picking.type'].sudo().create({
                'name': _('Restaurant Orders'),
                'code': 'outgoing',
                'sequence_code': 'RES',
                'warehouse_id': warehouse.id,
                'company_id': self.id,
                'default_location_src_id': ready.id,
                'default_location_dest_id': self.env.ref('stock.stock_location_customers').id,
                'is_kitchen_restaurant': True,
            })
        self._kitchen_leftover_location('waste')
        self._kitchen_leftover_location('ashram')
        self.env['pos.config'].sudo().search([
            ('company_id', '=', self.id),
            ('module_pos_restaurant', '=', True),
            ('is_kitchen_pos', '=', False),
        ]).write({'is_kitchen_pos': True, 'picking_type_id': restaurant_type.id})

        # The restaurant counts its own Cooking Entries.
        sequences = self.env['ir.sequence'].sudo()
        if not sequences.search([('code', '=', 'kitchen.cooking'), ('company_id', '=', self.id)]):
            shared = sequences.search([('code', '=', 'kitchen.cooking'), ('company_id', '=', False)], limit=1)
            if shared:
                shared.copy({
                    'company_id': self.id,
                    'name': '%s (%s)' % (shared.name, self.name),
                    'number_next': 1,
                })
        return {
            'kitchen': kitchen, 'ready': ready, 'cooking_type': cooking_type,
            'restaurant_type': restaurant_type,
        }

    def action_kitchen_setup(self):
        """Menu entry: set the kitchen up for the active company."""
        self.env.company._kitchen_setup()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _('Kitchen is set up for %s.', self.env.company.name),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    # ------------------------------------------------------------------
    # Order types: Dine In, Takeaway, Swiggy, Zomato
    # ------------------------------------------------------------------

    def _kitchen_order_types_setup(self):
        """Order types on the company's restaurant POS. Safe to run again.

        * Dine In: table orders, as before (the default).
        * Takeaway: asks the customer's name, adds the dishes' parcel
          charges, shows on the Order Status screen.
        * Swiggy / Zomato: ask the platform's order number, billed to the
          platform (its own payment method, the platform as the customer),
          shown on the Order Status screen.

        Odoo's own Delivery type is taken off the counter.
        """
        self.ensure_one()
        configs = self.env['pos.config'].sudo().search([
            ('company_id', '=', self.id), ('is_kitchen_pos', '=', True)])
        if not configs:
            raise UserError(_('Run Set Up Kitchen first: no restaurant POS is linked to the kitchen.'))
        Preset = self.env['pos.preset'].sudo()

        dine_in = self.env.ref('pos_restaurant.pos_takein_preset', raise_if_not_found=False) \
            or Preset.create({'name': _('Dine In')})
        takeaway = self.env.ref('pos_restaurant.pos_takeout_preset', raise_if_not_found=False) \
            or Preset.create({'name': _('Takeaway')})
        takeaway.write({
            'name': _('Takeaway'),
            'identification': 'name',
            # Counter takeaway is made now, not booked for a pickup slot.
            'use_timing': False,
            'kitchen_parcel': True,
            'kitchen_status_board': True,
        })
        if 'available_in_self' in Preset._fields:
            # The table QR code is for dine-in orders only.
            takeaway.available_in_self = False

        online = Preset
        methods = self.env['pos.payment.method']
        for name, color in ((_('Swiggy'), 2), (_('Zomato'), 1)):
            partner = self._kitchen_platform_partner(name)
            method = self._kitchen_platform_payment_method(name)
            methods |= method
            preset = Preset.search([('kitchen_online', '=', True), ('name', '=', name)], limit=1)
            vals = {
                'identification': 'none',
                'use_timing': False,
                'kitchen_online': True,
                'kitchen_status_board': True,
                'kitchen_partner_id': partner.id,
                'kitchen_payment_method_ids': [(4, method.id)],
            }
            if preset:
                preset.write(vals)
            else:
                preset = Preset.create(dict(vals, name=name, color=color))
            online |= preset

        parcel = configs.parcel_product_id[:1] or self._kitchen_parcel_product()
        delivery = self.env.ref('pos_restaurant.pos_delivery_preset', raise_if_not_found=False)
        configs.write({
            'use_presets': True,
            'default_preset_id': dine_in.id,
            'available_preset_ids': [(4, p.id) for p in dine_in | takeaway | online]
            + ([(3, delivery.id)] if delivery else []),
            'payment_method_ids': [(4, m.id) for m in methods],
            'parcel_product_id': parcel.id,
        })
        # Order types are shown in the POS menus (as pos_restaurant does).
        self.env.ref('point_of_sale.group_pos_preset').sudo().implied_by_ids |= self.env.ref('base.group_user')
        return {'dine_in': dine_in, 'takeaway': takeaway, 'online': online,
                'methods': methods, 'parcel': parcel, 'configs': configs}

    def _kitchen_platform_partner(self, name):
        Partner = self.env['res.partner'].sudo()
        partner = Partner.search([
            ('name', '=', name), ('is_company', '=', True),
            ('company_id', 'in', [self.id, False]),
        ], limit=1)
        if not partner:
            vals = {'name': name, 'is_company': True, 'customer_rank': 1}
            if 'customer_type' in Partner._fields:
                vals['customer_type'] = 'registered'
            partner = Partner.create(vals)
        return partner

    def _kitchen_platform_payment_method(self, name):
        """A Customer Account method: the bill stays owed by the platform
        until its payout, and the cash drawer is not touched."""
        Method = self.env['pos.payment.method'].sudo()
        method = Method.search([('name', '=', name), ('company_id', '=', self.id)], limit=1)
        if not method:
            method = Method.create({
                'name': name,
                'company_id': self.id,
                'journal_id': False,
                'split_transactions': False,
            })
        return method

    def _kitchen_parcel_product(self):
        """The "Parcel Charges" bill line, taxed like the dishes."""
        Product = self.env['product.product'].sudo()
        product = Product.search([
            ('default_code', '=', 'PARCEL'), ('company_id', 'in', [self.id, False])], limit=1)
        if product:
            return product
        dishes = Product.search([
            ('kitchen_item_type', '=', 'dish'), ('company_id', 'in', [self.id, False])])
        taxes = Counter(
            tuple(dish.taxes_id.filtered(lambda t: t.company_id == self).ids) for dish in dishes
        ).most_common(1)
        return Product.create({
            'name': _('Parcel Charges'),
            'default_code': 'PARCEL',
            'type': 'service',
            'sale_ok': True,
            'purchase_ok': False,
            'available_in_pos': False,
            'list_price': 0.0,
            'company_id': self.id,
            'taxes_id': [(6, 0, list(taxes[0][0]) if taxes else [])],
        })

    # ------------------------------------------------------------------
    # Points scheme (restaurant)
    # ------------------------------------------------------------------

    def _kitchen_points_setup(self):
        """The restaurant's points scheme on Odoo loyalty, made once (later
        edits to rates are kept): 1 point per Rs 100 spent, whole points;
        100 points = Rs 100 off a bill of Rs 699 or more, once per bill; no
        points on Swiggy / Zomato orders. Restaurant counters only."""
        self.ensure_one()
        configs = self.env['pos.config'].sudo().search([
            ('company_id', '=', self.id), ('is_kitchen_pos', '=', True)])
        if not configs:
            raise UserError(_('Run Set Up Kitchen first: no restaurant POS is linked to the kitchen.'))
        Program = self.env['loyalty.program'].sudo()
        online = self.env['pos.preset'].sudo().search([('kitchen_online', '=', True)])
        program = Program.search([
            ('program_type', '=', 'loyalty'), ('pos_whole_points', '=', True),
            ('company_id', '=', self.id)], limit=1)
        if not program:
            program = Program.create({
                'name': _('Santhigiri Points'),
                'program_type': 'loyalty',
                'company_id': self.id,
                'currency_id': self.currency_id.id,
            })
            program.write({
                'applies_on': 'both',
                'trigger': 'auto',
                'portal_point_name': _('Points'),
                'portal_visible': True,
                'sale_ok': False,
                'pos_whole_points': True,
                'rule_ids': [(5, 0, 0), (0, 0, {
                    'mode': 'auto',
                    'reward_point_mode': 'money',
                    'reward_point_amount': 0.01,
                    'minimum_amount': 0.0,
                })],
                'reward_ids': [(5, 0, 0), (0, 0, {
                    'reward_type': 'discount',
                    'description': _('Rs 100 off (100 points)'),
                    'discount': 100.0,
                    'discount_mode': 'per_order',
                    'discount_applicability': 'order',
                    'required_points': 100.0,
                    'pos_min_order_amount': 699.0,
                    'pos_once_per_order': True,
                })],
            })
        program.write({
            'pos_ok': True,
            'pos_config_ids': [(4, c.id) for c in configs],
            'pos_excluded_preset_ids': [(4, p.id) for p in online],
        })
        return program

    def action_kitchen_order_types_setup(self):
        """Menu entry: Set Up Order Types for the active company."""
        self.env.company._kitchen_order_types_setup()
        self.env.company._kitchen_points_setup()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _('Order types Dine In, Takeaway, Swiggy and Zomato and the points scheme are set up on the restaurant POS.'),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
