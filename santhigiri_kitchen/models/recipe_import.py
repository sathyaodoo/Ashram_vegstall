# -*- coding: utf-8 -*-
"""Import Recipes from an Excel sheet: one row per ingredient.

    Dish / Item | Batch Yield | Yield Unit | Portion Size | Cook Time (min) |
    Expected Wastage % | Ingredient | Quantity | Unit | Method

The recipe columns are read from the item's first row that has them; the
following rows of the same item only need Ingredient, Quantity and Unit.
Items and ingredients must already exist (name or Internal Reference).
Every recipe comes in as a draft to check and approve: an item with a draft
recipe gets it replaced, an item with an approved recipe gets a new version.
Nothing is imported while any row has an error.
"""
import base64
import csv
import io
from collections import OrderedDict

from odoo import _, fields, models
from odoo.exceptions import UserError

#: Template columns: (key, header, width, help).
COLUMNS = [
    ('item', 'Dish / Item', 30, 'Dish or semi-finished item, by name or Internal Reference. Required.'),
    ('yield_qty', 'Batch Yield', 12, 'What one batch makes, e.g. 50 (plates) or 10 (L). Required on the first row.'),
    ('yield_uom', 'Yield Unit', 11, "Unit of the yield; empty: the item's own unit."),
    ('portion', 'Portion Size', 18, 'e.g. 1 plate - 350 g.'),
    ('cook_time', 'Cook Time (min)', 14, 'Minutes to cook one batch.'),
    ('wastage', 'Expected Wastage %', 18, 'Normal loss of a batch, 0 to 99.'),
    ('ingredient', 'Ingredient', 30, 'Raw material or semi-finished item, by name or Internal Reference. Required.'),
    ('qty', 'Quantity', 10, 'Quantity of the ingredient for one batch. Required.'),
    ('uom', 'Unit', 9, "kg, g, L, ml, Units ...; empty: the ingredient's own unit."),
    ('method', 'Method', 40, 'How it is cooked (first row of the item).'),
]
RECIPE_KEYS = ('yield_qty', 'yield_uom', 'portion', 'cook_time', 'wastage', 'method')
#: Usual ways of writing a unit, to Odoo's unit names.
UOM_ALIASES = {
    'kgs': 'kg', 'kilo': 'kg', 'kilogram': 'kg', 'kilograms': 'kg',
    'gm': 'g', 'gms': 'g', 'gram': 'g', 'grams': 'g', 'grm': 'g',
    'l': 'L', 'ltr': 'L', 'ltrs': 'L', 'litre': 'L', 'litres': 'L', 'liter': 'L', 'liters': 'L', 'lit': 'L',
    'mls': 'ml', 'millilitre': 'ml', 'milliliter': 'ml',
    'nos': 'Units', 'no': 'Units', 'pcs': 'Units', 'pc': 'Units', 'piece': 'Units', 'pieces': 'Units',
    'unit': 'Units', 'each': 'Units',
}
EXAMPLE_ROWS = [
    ['SAMBAR', 20, 'L', '1 cup - 150 ml', 60, 5, 'TOOR DAL', 2, 'kg', 'Cook dal, add vegetables and sambar powder.'],
    ['SAMBAR', '', '', '', '', '', 'TOMATO', 1.5, 'kg', ''],
    ['SAMBAR', '', '', '', '', '', 'SAMBAR POWDER', 250, 'g', ''],
    ['IDIYAPPAM', 100, 'Units', '3 pieces', 45, 2, 'RICE POWDER', 5, 'kg', ''],
    ['IDIYAPPAM', '', '', '', '', '', 'COCONUT OIL', 100, 'ml', ''],
]


def _norm(value):
    return ' '.join(str(value or '').split()).upper()


def _uom_root(uom):
    while uom.relative_uom_id:
        uom = uom.relative_uom_id
    return uom


class KitchenRecipeImport(models.TransientModel):
    _name = 'kitchen.recipe.import'
    _description = 'Import Recipes'

    file = fields.Binary(string='File', help='The filled template (.xlsx) or a .csv with the same columns.')
    filename = fields.Char()
    template_file = fields.Binary(readonly=True, attachment=False)
    result = fields.Text(readonly=True)

    # -- Template -------------------------------------------------------------
    def action_download_template(self):
        self.ensure_one()
        self.template_file = base64.b64encode(self._template_bytes())
        return {
            'type': 'ir.actions.act_url', 'target': 'self',
            'url': '/web/content/?model=%s&id=%s&field=template_file&download=true&filename=%s'
                   % (self._name, self.id, 'Recipe_Import_Template.xlsx'),
        }

    def _template_bytes(self):
        import xlsxwriter
        buffer = io.BytesIO()
        book = xlsxwriter.Workbook(buffer, {'in_memory': True})
        head = book.add_format({'bold': True, 'bg_color': '#1F4E78', 'font_color': 'white', 'border': 1,
                                'text_wrap': True, 'valign': 'vcenter'})
        required = book.add_format({'bold': True, 'bg_color': '#C00000', 'font_color': 'white', 'border': 1,
                                    'text_wrap': True, 'valign': 'vcenter'})
        wrap = book.add_format({'text_wrap': True, 'valign': 'top'})
        bold = book.add_format({'bold': True})

        sheet = book.add_worksheet('Recipes')
        sheet.set_row(0, 30)
        sheet.freeze_panes(1, 1)
        for col, (key, header, width, tip) in enumerate(COLUMNS):
            fmt = required if key in ('item', 'yield_qty', 'ingredient', 'qty') else head
            sheet.write(0, col, header, fmt)
            sheet.set_column(col, col, width)
            sheet.write_comment(0, col, tip)
        units = sorted(self.env['uom.uom'].search([]).mapped('name'))
        sheet.data_validation(1, 2, 5000, 2, {'validate': 'list', 'source': units, 'ignore_blank': True,
                                              'error_type': 'warning'})
        sheet.data_validation(1, 8, 5000, 8, {'validate': 'list', 'source': units, 'ignore_blank': True,
                                              'error_type': 'warning'})

        example = book.add_worksheet('Example')
        for col, (_key, header, width, _tip) in enumerate(COLUMNS):
            example.write(0, col, header, head)
            example.set_column(col, col, width)
        for row, values in enumerate(EXAMPLE_ROWS, start=1):
            for col, value in enumerate(values):
                example.write(row, col, value)

        guide = book.add_worksheet('How to Fill')
        guide.set_column(0, 0, 22)
        guide.set_column(1, 1, 90)
        lines = [
            ('One row per ingredient', 'Write the item on every row of its recipe; give the batch details '
                                       '(yield, portion, cook time, wastage, method) on its first row only.'),
            ('Red columns', 'Required: Dish / Item, Batch Yield (first row), Ingredient, Quantity.'),
            ('Items', 'Dishes, semi-finished items and ingredients must already be in Odoo: write the name '
                      'exactly as in Odoo, or its Internal Reference. The item must be a Dish or '
                      'Semi-finished item (Kitchen Item on its form).'),
            ('Quantities', 'For ONE batch, i.e. the yield in Batch Yield. Units: kg, g, L, ml, Units ... '
                           '(list on the Units sheet); empty = the item\'s own unit.'),
            ('Semi-finished items', 'Can be ingredients of a dish (e.g. SAMBAR in MEALS); give them their '
                                    'own recipe too.'),
            ('After the import', 'Recipes come in as Draft: check and Approve them in Kitchen > Recipes. '
                                 'An item with a draft recipe gets it replaced; an item with an approved '
                                 'recipe gets a new version.'),
            ('Errors', 'Nothing is imported while a row has an error; the list says which row and why.'),
        ]
        guide.write(0, 0, 'Recipe Import', bold)
        for row, (title, text) in enumerate(lines, start=2):
            guide.write(row, 0, title, bold)
            guide.write(row, 1, text, wrap)

        unit_sheet = book.add_worksheet('Units')
        unit_sheet.write(0, 0, 'Units in Odoo', bold)
        unit_sheet.set_column(0, 0, 20)
        for row, name in enumerate(units, start=1):
            unit_sheet.write(row, 0, name)
        book.close()
        return buffer.getvalue()

    # -- Reading --------------------------------------------------------------
    def _read_rows(self):
        """[(row number, {key: value})] from the uploaded file."""
        if not self.file:
            raise UserError(_('Choose the filled template to import.'))
        data = base64.b64decode(self.file)
        name = (self.filename or '').lower()
        if name.endswith('.csv'):
            text = data.decode('utf-8-sig', errors='replace')
            table = list(csv.reader(io.StringIO(text)))
        else:
            import openpyxl
            try:
                book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            except Exception as error:
                raise UserError(_('The file could not be read as an Excel (.xlsx) file: %s', error))
            sheet = book['Recipes'] if 'Recipes' in book.sheetnames else book.worksheets[0]
            table = [list(row) for row in sheet.iter_rows(values_only=True)]
        if not table:
            raise UserError(_('The file is empty.'))
        by_header = {_norm(header): key for key, header, _w, _t in COLUMNS}
        keys = [by_header.get(_norm(cell)) for cell in table[0]]
        missing = [header for key, header, _w, _t in COLUMNS
                   if key in ('item', 'yield_qty', 'ingredient', 'qty') and key not in keys]
        if missing:
            raise UserError(_('Columns missing in the first row: %s. Use the template.', ', '.join(missing)))
        rows = []
        for number, cells in enumerate(table[1:], start=2):
            values = {key: cell for key, cell in zip(keys, cells) if key}
            values = {k: (v.strip() if isinstance(v, str) else v) for k, v in values.items()}
            if not any(values.get(k) not in (None, '') for k in ('item', 'ingredient', 'qty')):
                continue
            rows.append((number, values))
        if not rows:
            raise UserError(_('No recipe rows in the file.'))
        return rows

    # -- Matching -------------------------------------------------------------
    def _find(self, model, value, domain):
        """By Internal Reference, else by name (case and spacing ignored)."""
        text = ' '.join(str(value).split())
        if isinstance(value, float) and value.is_integer():
            text = str(int(value))
        Model = self.env[model].with_context(active_test=True)
        found = Model.search(domain + [('default_code', '=ilike', text)])
        if len(found) != 1:
            found = Model.search(domain + [('name', '=ilike', text)])
        return found

    def _find_uom(self, value, base, row, errors, what):
        if value in (None, ''):
            return base
        text = str(value).strip()
        name = UOM_ALIASES.get(text.lower(), text)
        uom = self.env['uom.uom'].search([('name', '=ilike', name)], limit=1)
        if not uom:
            errors.append(_('Row %(row)s: unit "%(unit)s" not found.', row=row, unit=text))
            return base
        if _uom_root(uom) != _uom_root(base):
            errors.append(_('Row %(row)s: %(what)s is in %(base)s, it cannot be measured in %(unit)s.',
                            row=row, what=what, base=base.name, unit=uom.name))
            return base
        return uom

    @staticmethod
    def _number(value, row, label, errors, required=False):
        if value in (None, ''):
            if required:
                errors.append(_('Row %(row)s: %(label)s is required.', row=row, label=label))
            return 0.0
        try:
            return float(str(value).replace(',', ''))
        except ValueError:
            errors.append(_('Row %(row)s: %(label)s "%(value)s" is not a number.', row=row, label=label, value=value))
            return 0.0

    def _parse(self, rows):
        """{item template: recipe values} and the list of errors."""
        company = self.env.company
        company_domain = [('company_id', 'in', [company.id, False])]
        errors = []
        recipes = OrderedDict()
        for row, values in rows:
            if values.get('item') in (None, ''):
                errors.append(_('Row %s: Dish / Item is empty.', row))
                continue
            items = self._find('product.template', values['item'], company_domain)
            if len(items) != 1:
                errors.append(_('Row %(row)s: item "%(item)s" %(why)s.', row=row, item=values['item'],
                                why=_('not found') if not items else _('is in Odoo more than once: use its Internal Reference')))
                continue
            if items.kitchen_item_type not in ('dish', 'semi'):
                errors.append(_('Row %(row)s: %(item)s is not a Dish or Semi-finished item (set Kitchen Item on it).',
                                row=row, item=items.display_name))
                continue
            recipe = recipes.setdefault(items, {'row': row, 'lines': []})
            for key in RECIPE_KEYS:
                if values.get(key) not in (None, '') and key not in recipe:
                    recipe[key] = (values[key], row)

            if values.get('ingredient') in (None, ''):
                errors.append(_('Row %s: Ingredient is empty.', row))
                continue
            ingredients = self._find('product.product', values['ingredient'],
                                     company_domain + [('type', '=', 'consu')])
            if len(ingredients) != 1:
                errors.append(_('Row %(row)s: ingredient "%(item)s" %(why)s.', row=row, item=values['ingredient'],
                                why=_('not found') if not ingredients else _('is in Odoo more than once: use its Internal Reference')))
                continue
            if ingredients.product_tmpl_id == items:
                errors.append(_('Row %(row)s: %(item)s cannot be an ingredient of itself.', row=row, item=items.display_name))
                continue
            qty = self._number(values.get('qty'), row, _('Quantity'), errors, required=True)
            if values.get('qty') not in (None, '') and qty <= 0:
                errors.append(_('Row %s: Quantity must be more than 0.', row))
            uom = self._find_uom(values.get('uom'), ingredients.uom_id, row, errors, ingredients.display_name)
            recipe['lines'].append({'product_id': ingredients.id, 'product_qty': qty, 'product_uom_id': uom.id})

        parsed = OrderedDict()
        for item, recipe in recipes.items():
            row = recipe['row']
            yield_value, yield_row = recipe.get('yield_qty', (None, row))
            yield_qty = self._number(yield_value, yield_row, _('Batch Yield'), errors, required=True)
            if yield_value not in (None, '') and yield_qty <= 0:
                errors.append(_('Row %s: Batch Yield must be more than 0.', yield_row))
            uom_value, uom_row = recipe.get('yield_uom', (None, row))
            yield_uom = self._find_uom(uom_value, item.uom_id, uom_row, errors, item.display_name)
            wastage_value, wastage_row = recipe.get('wastage', (None, row))
            wastage = self._number(wastage_value, wastage_row, _('Expected Wastage %'), errors)
            if not 0 <= wastage < 100:
                errors.append(_('Row %s: Expected Wastage must be between 0 and 99.', wastage_row))
            cook_value, cook_row = recipe.get('cook_time', (None, row))
            vals = {
                'product_qty': yield_qty, 'product_uom_id': yield_uom.id, 'expected_wastage': wastage,
                'cook_time': self._number(cook_value, cook_row, _('Cook Time'), errors),
                'portion_size': str(recipe['portion'][0]) if 'portion' in recipe else False,
                'recipe_note': str(recipe['method'][0]) if 'method' in recipe else False,
                'bom_line_ids': [fields.Command.create(line) for line in recipe['lines']],
            }
            parsed[item] = vals
        return parsed, errors

    # -- Import ---------------------------------------------------------------
    def action_import(self):
        self.ensure_one()
        parsed, errors = self._parse(self._read_rows())
        if errors:
            shown = errors[:60]
            more = len(errors) - len(shown)
            raise UserError(_('Nothing was imported. Correct these rows and import again:\n\n%s', '\n'.join(shown))
                            + (_('\n... and %s more.', more) if more else ''))
        Bom = self.env['mrp.bom']
        company = self.env.company
        done = {'new': [], 'version': [], 'replaced': []}
        recipes = Bom
        for item, vals in parsed.items():
            existing = Bom.search([('product_tmpl_id', '=', item.id), ('product_id', '=', False),
                                   ('company_id', 'in', [company.id, False]), ('is_kitchen_recipe', '=', True)],
                                  order='recipe_version desc, id desc')
            draft = existing.filtered(lambda b: b.recipe_state == 'draft')[:1]
            if draft:
                draft.bom_line_ids.unlink()
                draft.write(vals)
                recipes |= draft
                done['replaced'].append(item.display_name)
                continue
            version = existing[:1].recipe_version + 1 if existing else 1
            recipes |= Bom.create(dict(vals, product_tmpl_id=item.id, company_id=company.id,
                                       recipe_version=version, consumption='flexible',
                                       effective_date=fields.Date.context_today(self)))
            done['version' if existing else 'new'].append(item.display_name)
        summary = [_('%s recipe(s) imported as Draft: check and approve them.', len(recipes))]
        for key, label in (('new', _('New')), ('version', _('New version of an approved recipe')),
                           ('replaced', _('Draft replaced'))):
            if done[key]:
                summary.append('%s (%s): %s' % (label, len(done[key]), ', '.join(done[key])))
        self.result = '\n'.join(summary)
        action = self.env['ir.actions.act_window']._for_xml_id('santhigiri_kitchen.action_kitchen_recipe')
        action['domain'] = [('id', 'in', recipes.ids)]
        action['name'] = _('Imported Recipes')
        return action
