# -*- coding: utf-8 -*-
import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.barcode import get_barcode_check_digit

#: The Yes Weigh label-printing scale prints a Code 128 label:
#: 7-digit item code + '#' + weight in grams (5 digits), e.g.
#: 0000084#02170 = 2.170 kg. Rule data/barcode_rule.xml reads it.
SCALE_CODE_DIGITS = 7
SCALE_SEPARATOR = '#'
#: How the scale writes the PLU into its label: the TOMATO label (PLU 54)
#: read 0000084, i.e. the PLU taken as a hexadecimal number. 'decimal' if
#: the scale writes the PLU as it is.
SCALE_CODE_PARAM = 'santhigiri_supermarket.scale_label_code'
#: In-store codes for items without a printed barcode (bakery, repacked):
#: 20 is reserved for in-store use and none of Odoo's barcode rules claim it.
INSTORE_PREFIX = '20'
#: What the scales hold of an item: a change marks it for the next Export to Scale.
SCALE_FIELDS = {'name', 'list_price', 'supermarket_plu', 'barcode', 'taxes_id', 'uom_id', 'sale_ok'}


def ean13(first_twelve):
    """EAN-13 from its first twelve digits."""
    return first_twelve + str(get_barcode_check_digit(first_twelve + '0'))


def scale_code(code):
    """The PLU as the scale shows it: a number without leading zeros."""
    code = (code or '').strip()
    return str(int(code)) if code.isdigit() else code


def scale_label_number(env, plu):
    """The item code the scale prints in its label for this PLU."""
    mode = env['ir.config_parameter'].sudo().get_param(SCALE_CODE_PARAM, 'hex')
    number = int(plu, 16) if mode == 'hex' else int(plu)
    return str(number).zfill(SCALE_CODE_DIGITS)


def weighed_item_barcode(env, plu):
    """The item's own barcode for a scale code: the label's barcode with
    the weight set to zero, which is how Odoo looks the item up."""
    return scale_label_number(env, plu) + SCALE_SEPARATOR + '00000'


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    supermarket_plu = fields.Char(
        string='Scale Item Code (PLU)', size=6, copy=False,
        help='The PLU number of this item on the weighing scales, e.g. 54 '
             'for TOMATO. Items sold by weight get the barcode of their scale '
             'labels (item code # weight in grams); every item with a PLU is '
             'sent to the scales by Export to Scale.',
    )

    supermarket_scale_changed = fields.Boolean(
        string='Price Changed', copy=False, readonly=True,
        help='Changed since the last Export to Scale (rate, name, scale code, barcode, GST or '
             'unit): the next export sends it to the scales.',
    )

    supermarket_mrp = fields.Float(
        string='MRP', digits='Product Price',
        help='Maximum Retail Price printed on the pack, tax included. '
             'The selling rate can never be set above it.',
    )

    _supermarket_plu_uniq = models.Constraint(
        'unique (supermarket_plu)',
        'Another item already uses this scale code.',
    )

    @api.constrains('supermarket_plu')
    def _check_supermarket_plu(self):
        for template in self:
            code = template.supermarket_plu
            if code and (not re.fullmatch(r'[1-9]\d{0,5}', code)
                         or len(scale_label_number(self.env, code)) > SCALE_CODE_DIGITS):
                raise ValidationError(_('The scale item code is the PLU number on the scale, e.g. 54.'))

    @api.constrains('supermarket_mrp', 'list_price', 'taxes_id')
    def _check_supermarket_mrp(self):
        """The customer pays the rate with GST: that can never exceed the MRP."""
        for template in self:
            if not template.supermarket_mrp:
                continue
            company = template.company_id or self.env.company
            taxes = template.taxes_id._filter_taxes_by_company(company)
            price = taxes.compute_all(template.list_price, currency=template.currency_id)['total_included'] \
                if taxes else template.list_price
            if template.currency_id.compare_amounts(price, template.supermarket_mrp) > 0:
                raise ValidationError(_(
                    '%(item)s: the selling rate with GST %(rate)s is above the MRP %(mrp)s.',
                    item=template.display_name, rate=round(price, 2), mrp=template.supermarket_mrp))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('supermarket_plu'):
                vals['supermarket_plu'] = scale_code(vals['supermarket_plu'])
                vals.setdefault('supermarket_scale_changed', True)
        templates = super().create(vals_list)
        templates._supermarket_set_barcode()
        templates._supermarket_auto_barcode()
        return templates

    def _supermarket_needs_barcode(self):
        """Sold at the Supermarket counter (or baked for it) and nothing to
        scan yet."""
        self.ensure_one()
        if self.barcode or self.supermarket_plu or self.type == 'service' or self.product_variant_count != 1:
            return False
        if self.env.context.get('supermarket_no_auto_barcode'):
            return False
        section = self.env['pos.category'].sudo().search([('name', '=', 'Supermarket'), ('parent_id', '=', False)],
                                                         limit=1)
        if section and self.pos_categ_ids.filtered_domain([('id', 'child_of', section.id)]):
            return True
        # Baked for the Supermarket (the Bakery module adds this item type).
        return 'kitchen_item_type' in self._fields and self.kitchen_item_type == 'bakery'

    def _supermarket_auto_barcode(self):
        for template in self:
            if template._supermarket_needs_barcode():
                template._supermarket_assign_instore_barcode()

    def _supermarket_assign_instore_barcode(self):
        """Next free in-store EAN-13: 20 + running number + check digit."""
        self.ensure_one()
        Sequence = self.env['ir.sequence'].sudo()
        Product = self.env['product.product'].with_context(active_test=False).sudo()
        while True:
            code = ean13(INSTORE_PREFIX + Sequence.next_by_code('supermarket.instore.barcode').zfill(10)[-10:])
            if not Product.search_count([('barcode', '=', code)]):
                break
        self.product_variant_ids[:1].barcode = code
        return code

    def action_supermarket_generate_barcode(self):
        """Button / list action: an in-store barcode for every selected item
        that has none (scale items keep their weight barcode)."""
        done = self.filtered(lambda t: not t.barcode and not t.supermarket_plu and t.product_variant_count == 1)
        for template in done:
            template._supermarket_assign_instore_barcode()
        skipped = len(self) - len(done)
        message = _('%s barcode(s) generated.', len(done))
        if skipped:
            message += ' ' + _('%s item(s) skipped: they already have a barcode, a scale code or variants.', skipped)
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success' if done else 'warning', 'message': message,
                       'next': {'type': 'ir.actions.act_window_close'} if len(self) == 1 else False},
        }

    def write(self, vals):
        if vals.get('supermarket_plu'):
            vals = dict(vals, supermarket_plu=scale_code(vals['supermarket_plu']))
        watch = bool(SCALE_FIELDS & set(vals)) and 'supermarket_scale_changed' not in vals
        before = {t.id: t._supermarket_scale_signature() for t in self} if watch else {}
        result = super().write(vals)
        if vals.get('supermarket_plu') or 'uom_id' in vals:
            self._supermarket_set_barcode()
        if watch:
            changed = self.filtered(lambda t: t.supermarket_plu and before[t.id] != t._supermarket_scale_signature())
            if changed:
                super(ProductTemplate, changed).write({'supermarket_scale_changed': True})
        return result

    def _supermarket_scale_signature(self):
        """What the scale file holds of this item."""
        self.ensure_one()
        return (self.name, self.list_price, self.supermarket_plu, self.barcode,
                tuple(sorted(self.taxes_id.ids)), self.uom_id.id, self.sale_ok)

    def _supermarket_is_weighed(self):
        """Sold by weight: its unit is kg or another unit of mass."""
        self.ensure_one()
        kg = self.env.ref('uom.product_uom_kgm')

        def root(uom):
            while uom.relative_uom_id:
                uom = uom.relative_uom_id
            return uom
        return root(self.uom_id) == root(kg)

    def _supermarket_set_barcode(self):
        """Items sold by weight are found by their scale label: their
        barcode is the label's with the weight at zero. Packed items keep
        their own barcode."""
        for template in self.filtered(lambda t: t.supermarket_plu and t.product_variant_count == 1):
            if template._supermarket_is_weighed():
                template.product_variant_ids.barcode = weighed_item_barcode(self.env, template.supermarket_plu)

    def action_supermarket_scale_export(self):
        """Today's Rates button: the price file for the scales."""
        return self.env['ir.actions.act_window']._for_xml_id('santhigiri_supermarket.action_supermarket_scale_export')

    @api.model
    def _supermarket_refresh_scale_barcodes(self):
        """After changing how the scale writes its codes (system parameter
        santhigiri_supermarket.scale_label_code): new barcodes for every
        weighed item."""
        self.with_context(active_test=False).search([('supermarket_plu', '!=', False)])._supermarket_set_barcode()


class ProductProduct(models.Model):
    _inherit = 'product.product'

    @api.model_create_multi
    def create(self, vals_list):
        # Created as a variant, the template exists before its variant does:
        # set the scale barcode once the variant is there.
        products = super().create(vals_list)
        products.product_tmpl_id.filtered(
            lambda t: not t.product_variant_ids[:1].barcode
        )._supermarket_set_barcode()
        products.product_tmpl_id._supermarket_auto_barcode()
        return products
