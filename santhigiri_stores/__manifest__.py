# -*- coding: utf-8 -*-
{
    'name': 'Stores',
    'version': '19.0.1.0.0',
    'category': 'Inventory/Inventory',
    'summary': 'Stores and Materials Management - Material Requisition, '
               'Indent, Purchase Order, Receipt, Issue, Return and '
               'Stock Register',
    'description': """
Stores - Santhigiri Restaurant Management System
================================================

Phase 1 stores process on Odoo 19 Community core only.

Process
-------
Material Requisition -> (issue from stock | Indent for the shortfall)
-> Approval -> Purchase Order -> Receipt -> Issue to Department

Stock model
-----------
* One central **Main Store** receives every vendor delivery.
* Kitchen, Juice, Bakery and the other departments are internal stock
  locations, filled only by issues from the Main Store.
* Issues and returns are internal transfers, so valuation stays put and
  traceability keeps working.

Highlights
----------
* Material Requisition with partial issue, short close and one-click
  Indent for whatever the Main Store cannot cover.
* Indent with a configurable approval matrix (amount, department, item
  category) and any number of levels.
* Several Indents turn into one Purchase Order, with the same item from
  different departments merged onto one order line.
* Purchase Order uses the standard Odoo approval step, with reject and
  revise reasons, Direct / Local purchase type and the Local Purchase
  bill-date check.
* Receipts record accepted and rejected quantity; over-receipt is blocked.
* Department returns, wastage with reason codes, reordering rules that
  raise Indents, financial-year document numbers, the Stock Register
  and Stock Ageing (also from the item form).
""",
    'author': 'Oskloud',
    'website': 'https://www.oskloud.com',
    'depends': [
        'mail',
        'stock',
        # picking_type_id / qty_received on the Purchase Order.
        'purchase_stock',
        # HSN code on the product.
        'l10n_in',
        # Batches with expiry dates; expired stock is never issued.
        'product_expiry',
        # Alternative RFQs to several vendors and their comparison.
        'purchase_requisition',
    ],
    'data': [
        # Security
        'security/stores_security.xml',
        'security/ir.model.access.csv',

        # Data
        'data/ir_sequence_data.xml',
        'data/stores_data.xml',
        'data/indent_due_alert_data.xml',

        # Wizards
        'wizard/indent_make_po_views.xml',
        'wizard/requisition_issue_views.xml',
        'wizard/department_return_views.xml',
        'wizard/reason_views.xml',
        'wizard/grn_views.xml',

        # Views
        'views/stock_location_views.xml',
        'views/res_users_views.xml',
        'views/approval_rule_views.xml',
        'views/stores_indent_views.xml',
        'views/stores_requisition_views.xml',
        'views/purchase_order_views.xml',
        'views/account_move_views.xml',
        'views/stock_picking_views.xml',
        'views/stock_orderpoint_views.xml',
        'views/product_views.xml',
        'views/res_partner_views.xml',
        'views/res_config_settings_views.xml',
        'views/register_views.xml',
        'views/item_ledger_views.xml',

        # Reports
        'report/stock_register_views.xml',
        'report/stock_ageing_views.xml',
        'report/stock_movement_views.xml',
        'views/stores_damage_views.xml',
        'views/wastage_reason_views.xml',
        'views/stores_stock_count_views.xml',
        'views/stores_weight_loss_views.xml',
        'report/report_actions.xml',
        'report/stores_report_templates.xml',
        'report/stock_register_templates.xml',
        'report/stock_count_templates.xml',
        'report/comparative_statement_templates.xml',

        # Menus - always last
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'santhigiri_stores/static/src/scss/item_ledger.scss',
            'santhigiri_stores/static/src/js/item_ledger.js',
            'santhigiri_stores/static/src/xml/item_ledger.xml',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
