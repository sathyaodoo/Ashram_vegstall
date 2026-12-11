# -*- coding: utf-8 -*-
from lxml import etree

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCompanyScope(TransactionCase):
    """Hospital / College fields and rules stay out of the retail company."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.retail = cls.env['res.company'].create({'name': 'Retail Scope Co', 'hide_institution_fields': True})
        cls.hospital = cls.env.ref('base.main_company')
        cls.env.user.company_ids |= cls.retail

    def _form(self, model, company):
        arch = self.env[model].with_company(company).get_views([(False, 'form')])['views']['form']['arch']
        return etree.fromstring(arch)

    def test_forms_hide_the_hospital_fields(self):
        for model, name in (('product.template', 'medicine_ok'), ('res.partner', 'is_student'),
                            ('hr.employee', 'is_rmo'), ('purchase.order', 'approval_state'),
                            ('stock.picking', 'is_academic_consumable')):
            node = self._form(model, self.retail).xpath("//field[@name='%s']" % name)[0]
            self.assertIn('hide_institution_fields', node.get('invisible', ''), '%s.%s' % (model, name))
        product = self.env['product.template'].create({'name': 'Scope Tea'})
        self.assertTrue(product.with_company(self.retail).hide_institution_fields)
        self.assertFalse(product.with_company(self.hospital).hide_institution_fields)

    def test_receipt_skips_the_hospital_qc_in_the_retail_company(self):
        def receipt(company):
            warehouse = self.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
            return self.env['stock.picking'].with_company(company).create({
                'picking_type_id': warehouse.in_type_id.id, 'company_id': company.id,
                'location_id': self.env.ref('stock.stock_location_suppliers').id,
                'location_dest_id': warehouse.lot_stock_id.id,
            })
        self.assertFalse(receipt(self.retail).qc_required)
        self.assertTrue(receipt(self.hospital).qc_required)

    def test_purchase_skips_the_hospital_approval_in_the_retail_company(self):
        self.env['hospital.purchase.approval.level'].create({
            'name': 'Level 1', 'min_amount': 0, 'approver_group_id': self.env.ref('base.group_system').id,
        })
        vendor = self.env['res.partner'].create({'name': 'Scope Vendor'})
        product = self.env['product.product'].create({'name': 'Scope Rice', 'purchase_ok': True})

        def order(company):
            return self.env['purchase.order'].with_company(company).create({
                'partner_id': vendor.id, 'company_id': company.id,
                'order_line': [fields.Command.create({'product_id': product.id, 'product_qty': 1, 'price_unit': 50})],
            })
        retail_order = order(self.retail)
        self.assertFalse(retail_order.required_approval_level_id)
        retail_order.button_confirm()
        self.assertEqual(retail_order.state, 'purchase')
        hospital_order = order(self.hospital)
        self.assertTrue(hospital_order.required_approval_level_id)

    def test_cashier_can_open_the_counter(self):
        """No employee field outside the public profile is fetched for
        users without HR rights (the POS cashier list)."""
        Employee = self.env['hr.employee']
        public = set(self.env['hr.employee.public']._fields)
        odoo_modules = set(self.env['ir.module.module'].search([('author', 'ilike', 'Odoo S.A.')]).mapped('name'))
        unsafe = [name for name, field in Employee._fields.items()
                  if field.store and field.prefetch is True and not field.groups and name not in public
                  and field.column_type and field._module not in odoo_modules]
        self.assertFalse(unsafe, 'Employee fields fetched for everyone but private: %s' % unsafe)
        config = self.env['pos.config'].search([], limit=1)
        if not config:
            self.skipTest('No POS counter in this database')
        company = config.company_id
        cashier = self.env['res.users'].create({
            'name': 'Scope Cashier', 'login': 'scope_cashier', 'company_id': company.id,
            'company_ids': [(6, 0, company.ids)],
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id, self.env.ref('point_of_sale.group_pos_user').id])],
        })
        waiter = self.env['hr.employee'].create({'name': 'Scope Waiter', 'company_id': company.id, 'doctor': False})
        config.basic_employee_ids |= waiter
        as_cashier = config.with_user(cashier).with_company(company)
        as_cashier._load_pos_data_read(as_cashier, as_cashier)

    def test_confirm_asks_about_alternatives(self):
        vendor_a = self.env['res.partner'].create({'name': 'Alt A', 'supplier_rank': 1})
        vendor_b = self.env['res.partner'].create({'name': 'Alt B', 'supplier_rank': 1})
        product = self.env['product.product'].create({'name': 'Alt Rice', 'purchase_ok': True})
        order = self.env['purchase.order'].with_company(self.retail).create({
            'partner_id': vendor_a.id, 'company_id': self.retail.id,
            'order_line': [fields.Command.create({'product_id': product.id, 'product_qty': 1, 'price_unit': 10})],
        })
        self.env['purchase.requisition.create.alternative'].create({
            'origin_po_id': order.id, 'partner_ids': [fields.Command.set(vendor_b.ids)], 'copy_products': True,
        }).action_create_alternative()
        action = order.button_confirm()
        self.assertEqual(action['res_model'], 'purchase.requisition.alternative.warning')
        self.assertEqual(order.state, 'draft')
        self.env[action['res_model']].with_context(action['context']).create({}).action_cancel_alternatives()
        self.assertEqual(order.state, 'purchase')
