# -*- coding: utf-8 -*-
{
    'name': 'Master Data',
    'version': '19.0.1.0.0',
    'category': 'Inventory/Purchase',
    'summary': 'Vendor, customer and item masters with approval, ratings, '
               'credit control, duplicate checks and change history',
    'description': """
Master Data - Santhigiri (BRS section 4)
========================================

Odoo 19 Community core only. One set of masters shared by every outlet.

Vendors (4.1)
-------------
* Vendor category and delivery schedule.
* Approved / Blocked: a blocked vendor (reason required) cannot be put on
  an RFQ or a Purchase Order. Only a Purchase Manager blocks or unblocks.
* Quality rating from the quantities accepted vs rejected at receipt,
  delivery rating from Odoo's on-time delivery rate.
* Price History and Rejection History (rejected or short receipts) on
  the vendor; service rating set by the purchase team.
* Vendor Performance report (BRS P-08): orders, value, price vs market,
  accepted / rejected / short, on-time %, lead time, payment terms and
  ratings per vendor over a period.

Customers (4.2)
---------------
* Customer type: walk-in, registered, institutional, staff, Ashram
  department (school, hospital, event).
* Institutional and Ashram customers wait for a Sales Manager's approval
  before a Sales Order can be confirmed for them.
* Credit limit (Odoo's): an order over the limit cannot be confirmed until
  a Sales Manager approves it (one level).

Items (4.4)
-----------
* Last purchase price, date and vendor; confirming a PO updates the
  vendor's price on the item, so the next RFQ proposes the last price paid.
* Storage condition: ambient, chilled or frozen.

Governance (4.6)
----------------
* Duplicate GSTIN, internal reference or barcode refused; same name or
  phone warned.
* Changes to the key fields are logged on the record (who, what, when).
""",
    'author': 'Oskloud',
    'website': 'https://www.oskloud.com',
    'depends': [
        # Rejected quantities at receipt, the Stores vendor list.
        'santhigiri_stores',
        # Sales Orders: customer approval and credit limit.
        'sale_management',
        # On-time delivery rate per vendor.
        'purchase_stock',
    ],
    'data': [
        'security/ir.model.access.csv',
        'wizard/vendor_block_views.xml',
        'views/res_partner_views.xml',
        'views/product_views.xml',
        'views/purchase_views.xml',
        'views/sale_order_views.xml',
        'views/vendor_performance_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'license': 'LGPL-3',
}
