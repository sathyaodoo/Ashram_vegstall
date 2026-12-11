# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

KITCHEN_ITEM_TYPES = [
    ('raw', 'Raw Material'),
    ('semi', 'Semi-finished'),
    ('dish', 'Dish'),
]

DISH_PREPARATIONS = [
    ('batch', 'Batch Cooked'),
    ('to_order', 'Made to Order'),
]

KITCHEN_STATIONS = [
    ('kitchen', 'Kitchen'),
    ('juice', 'Juice Counter'),
]

LEFTOVER_ACTIONS = [
    ('carry', 'Carry Forward'),
    ('ashram', 'Ashram'),
    ('waste', 'Wastage'),
]

STORAGE_CONDITIONS = [
    ('ambient', 'Ambient'),
    ('chilled', 'Chilled'),
    ('frozen', 'Frozen'),
    ('hot', 'Hot Holding'),
]


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    kitchen_item_type = fields.Selection(
        selection=KITCHEN_ITEM_TYPES,
        string='Kitchen Item',
        index=True,
        help='Raw Material: bought and issued to the kitchen.\n'
             'Semi-finished: cooked in the kitchen and used in other recipes '
             '(batter, sambar, gravy).\n'
             'Dish: what the restaurant sells.',
    )
    dish_preparation = fields.Selection(
        selection=DISH_PREPARATIONS,
        string='Preparation',
        help='Batch Cooked: cooked ahead with a Cooking Entry and sold from '
             'Ready Food stock.\n'
             'Made to Order: prepared when ordered; the recipe is consumed '
             'at the sale.',
    )
    kitchen_station = fields.Selection(
        selection=KITCHEN_STATIONS,
        string='Prepared At',
        default='kitchen',
        help='The counter that prepares this item and receives its orders.',
    )
    parcel_charge = fields.Float(
        string='Parcel Charge',
        digits='Product Price',
        help='Packing charge for one portion of this dish on a Takeaway '
             'order, added to the bill automatically.',
    )
    kitchen_shelf_life = fields.Float(
        string='Shelf Life (hours)',
        help='How long the cooked item stays fit to serve.',
    )
    kitchen_storage = fields.Selection(
        selection=STORAGE_CONDITIONS,
        string='Storage',
    )
    kitchen_leftover_action = fields.Selection(
        selection=LEFTOVER_ACTIONS,
        string='Leftover Goes To',
        default='carry',
        help='What the end-of-day close proposes for what is left at '
             'closing: keep it for tomorrow, send it to the Ashram or write '
             'it off. The cook can change it on the day.',
    )
    kitchen_recipe_count = fields.Integer(
        string='Recipes', compute='_compute_kitchen_recipe_count',
    )
    kitchen_ready_qty = fields.Float(
        string='Ready Food', compute='_compute_kitchen_stock',
        digits='Product Unit',
        help='Cooked and waiting to be sold, in the active company.',
    )
    kitchen_stock_qty = fields.Float(
        string='In Kitchen', compute='_compute_kitchen_stock',
        digits='Product Unit',
        help='On hand in the Kitchen and Juice Counter departments of the '
             'active company. Main Store stock is not counted.',
    )

    def _compute_kitchen_stock(self):
        for template in self:
            variants = template.product_variant_ids
            template.kitchen_ready_qty = sum(variants.mapped('kitchen_ready_qty'))
            template.kitchen_stock_qty = sum(variants.mapped('kitchen_stock_qty'))

    @api.depends('bom_ids')
    def _compute_kitchen_recipe_count(self):
        for template in self:
            template.kitchen_recipe_count = len(template.bom_ids)

    @api.constrains('kitchen_item_type', 'dish_preparation')
    def _check_dish_preparation(self):
        for template in self:
            if template.kitchen_item_type == 'dish' and not template.dish_preparation:
                raise ValidationError(_(
                    'Set how %(dish)s is prepared: Batch Cooked or Made to Order.',
                    dish=template.display_name,
                ))

    @api.model
    def _load_pos_data_fields(self, config):
        # Takeaway bills add the dish's parcel charge.
        return super()._load_pos_data_fields(config) + ['parcel_charge']

    def _kitchen_is_made_to_order(self):
        self.ensure_one()
        return self.kitchen_item_type == 'dish' and self.dish_preparation == 'to_order'

    def _kitchen_recipe_type(self):
        """Made to Order dishes have a Kit recipe: selling one consumes its
        ingredients from the counter, and the dish itself holds no stock.
        Everything else is cooked ahead by a Cooking Entry."""
        return 'phantom' if self._kitchen_is_made_to_order() else 'normal'

    @api.onchange('kitchen_item_type', 'dish_preparation')
    def _onchange_kitchen_item_type(self):
        if self.kitchen_item_type == 'dish':
            self.sale_ok = True
            self.dish_preparation = self.dish_preparation or 'batch'
        elif self.kitchen_item_type:
            self.dish_preparation = False
            self.sale_ok = False
        if self.kitchen_item_type:
            self.type = 'consu'
            self.is_storable = not self._kitchen_is_made_to_order()

    @api.model_create_multi
    def create(self, vals_list):
        templates = super().create(vals_list)
        templates.filtered('kitchen_item_type')._kitchen_sync_stock_settings()
        return templates

    def write(self, vals):
        res = super().write(vals)
        if {'kitchen_item_type', 'dish_preparation', 'is_storable'} & set(vals):
            self.filtered('kitchen_item_type')._kitchen_sync_stock_settings()
        return res

    def _kitchen_sync_stock_settings(self):
        """Raw materials, semi-finished items and batch-cooked dishes are
        kept in stock; Made to Order dishes are not."""
        for template in self:
            storable = not template._kitchen_is_made_to_order()
            if template.type != 'consu' or template.is_storable != storable:
                super(ProductTemplate, template).write({'type': 'consu', 'is_storable': storable})
            recipe_type = template._kitchen_recipe_type()
            wrong = template.with_context(active_test=False).bom_ids.filtered(lambda b: b.type != recipe_type)
            wrong.with_context(kitchen_recipe_unlock=True).write({'type': recipe_type})

    def action_kitchen_recipes(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('santhigiri_kitchen.action_kitchen_recipe')
        action['domain'] = [('product_tmpl_id', '=', self.id)]
        action['context'] = {
            'default_product_tmpl_id': self.id,
            'default_consumption': 'flexible',
        }
        return action


class ProductProduct(models.Model):
    _inherit = 'product.product'

    kitchen_ready_qty = fields.Float(
        string='Ready Food', compute='_compute_kitchen_stock',
        digits='Product Unit',
        help='Cooked and waiting to be sold, in the active company.',
    )
    kitchen_stock_qty = fields.Float(
        string='In Kitchen', compute='_compute_kitchen_stock',
        digits='Product Unit',
        help='On hand in the Kitchen and Juice Counter departments of the '
             'active company. Main Store stock is not counted.',
    )

    # The template settles Track Inventory (_kitchen_sync_stock_settings);
    # drop what the variant cached from the values it was given.
    @api.model_create_multi
    def create(self, vals_list):
        products = super().create(vals_list)
        products.invalidate_recordset(['type', 'is_storable'])
        return products

    def write(self, vals):
        res = super().write(vals)
        if {'kitchen_item_type', 'dish_preparation', 'is_storable'} & set(vals):
            self.invalidate_recordset(['type', 'is_storable'])
        return res

    def _compute_kitchen_stock(self):
        company = self.env.company
        ready = company._kitchen_ready_location()
        departments = company._kitchen_department_locations()
        ready_qty = dict.fromkeys(self.ids, 0.0)
        kitchen_qty = dict.fromkeys(self.ids, 0.0)
        products = self.filtered('id')
        if ready:
            for product in products.with_context(location=ready.id):
                ready_qty[product.id] = product.qty_available
        if departments:
            for product in products.with_context(location=departments.ids):
                kitchen_qty[product.id] = product.qty_available
        for product in self:
            product.kitchen_ready_qty = ready_qty.get(product.id, 0.0)
            product.kitchen_stock_qty = kitchen_qty.get(product.id, 0.0)

    def action_kitchen_cook(self):
        """Cooking Board: start a Cooking Entry for this item."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Cook %s', self.display_name),
            'res_model': 'kitchen.cooking',
            'view_mode': 'form',
            'views': [(self.env.ref('santhigiri_kitchen.kitchen_cooking_view_form').id, 'form')],
            'target': 'current',
            'context': {'default_product_id': self.id},
        }
