# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import UserError

#: The Stores department code of the Bakery.
BAKERY_CODE = 'BAK'


class ResCompany(models.Model):
    _inherit = 'res.company'

    def _bakery_department(self, raise_if_missing=False):
        self.ensure_one()
        bakery = self._kitchen_find_department(BAKERY_CODE)
        if not bakery and raise_if_missing:
            raise UserError(_('No Bakery department (code %(code)s) for %(company)s. Set up the Stores '
                              'departments first.', code=BAKERY_CODE, company=self.display_name))
        return bakery

    def _bakery_setup(self):
        """The Bakery bakes from its own ingredients (a preparation
        department, like the Kitchen) and keeps what it bakes until it is
        sent to the Supermarket. Safe to run again."""
        self.ensure_one()
        bakery = self._bakery_department(raise_if_missing=True)
        bakery.sudo().write({
            'kitchen_role': 'preparation',
            # Oldest batch first when sending on.
            'removal_strategy_id': self.env.ref('product_expiry.removal_fefo').id,
        })
        return bakery

    # ------------------------------------------------------------------
    # Bakery app menus: the Bakery's own records only
    # ------------------------------------------------------------------

    def _bakery_action(self, xmlid, **overrides):
        action = self.env['ir.actions.act_window']._for_xml_id(xmlid)
        context = dict(self.env.context)
        context.update(overrides.pop('context', {}))
        action.update(overrides, context=context)
        return action

    def action_bakery_baking(self):
        bakery = self.env.company._bakery_department(raise_if_missing=True)
        return self._bakery_action(
            'santhigiri_kitchen.action_kitchen_cooking', name=_('Baking Entries'),
            domain=[('department_id', '=', bakery.id)],
            context={'default_department_id': bakery.id, 'search_default_today': 1})

    def action_bakery_recipes(self):
        return self._bakery_action(
            'santhigiri_kitchen.action_kitchen_recipe', name=_('Recipes'),
            domain=[('product_tmpl_id.kitchen_item_type', '=', 'bakery')],
            context={'default_consumption': 'flexible', 'default_type': 'normal'})

    def action_bakery_items(self):
        return self._bakery_action(
            'product.product_template_action', name=_('Bakery Items'),
            domain=[('kitchen_item_type', '=', 'bakery')],
            context={'default_kitchen_item_type': 'bakery', 'default_is_storable': True,
                     'default_tracking': 'lot', 'default_use_expiration_date': True})

    def action_bakery_stock(self):
        bakery = self.env.company._bakery_department(raise_if_missing=True)
        return self._bakery_action(
            'santhigiri_supermarket.action_supermarket_stock', name=_('Bakery Stock'),
            domain=[('location_id', 'child_of', bakery.id), ('quantity', '!=', 0)])

    def action_bakery_requisitions(self):
        bakery = self.env.company._bakery_department(raise_if_missing=True)
        return self._bakery_action(
            'santhigiri_stores.action_stores_requisition', name=_('Requests from Main Store'),
            domain=[('department_id', '=', bakery.id)], context={'default_department_id': bakery.id})

    def action_bakery_transfers(self):
        bakery = self.env.company._bakery_department(raise_if_missing=True)
        return self._bakery_action(
            'stock.action_picking_tree_all', name=_('Sent to Supermarket'),
            domain=[('location_id', '=', bakery.id), ('location_dest_id.is_supermarket', '=', True)],
            context={'create': False})

    def action_bakery_expiry(self):
        bakery = self.env.company._bakery_department(raise_if_missing=True)
        return self._bakery_action(
            'santhigiri_stores.action_stores_expiry', name=_('Expiry Dates'),
            domain=[('location_id', 'child_of', bakery.id), ('expiration_date', '!=', False), ('quantity', '>', 0)])

    def action_bakery_analysis(self):
        bakery = self.env.company._bakery_department(raise_if_missing=True)
        return self._bakery_action(
            'santhigiri_kitchen.action_kitchen_cooking_analysis', name=_('Baking Analysis'),
            domain=[('state', '=', 'done'), ('department_id', '=', bakery.id)])

    def action_bakery_send(self):
        self.env.company._bakery_department(raise_if_missing=True)
        return {
            'type': 'ir.actions.act_window', 'name': _('Send to Supermarket'),
            'res_model': 'bakery.send.supermarket', 'view_mode': 'form', 'target': 'new',
        }
