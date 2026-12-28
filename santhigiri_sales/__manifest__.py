# -*- coding: utf-8 -*-
{
    'name': 'Sales Controls',
    'version': '19.0.1.0.0',
    'category': 'Sales/Sales',
    'summary': 'Sales Orders priced by sales price or MRP, customer-type price lists '
               'and discount approval',
    'description': """
Sales - Santhigiri (BRS section 6)
==================================

Odoo 19 Community core only. Quotation -> Sales Order -> Delivery ->
Invoice is Odoo's own flow; this module adds the BRS controls:

* Price basis on the order (BRS 4.4): *Sales Price* (price list) or *MRP*.
  With MRP every line is priced at the item's MRP, GST included, whatever
  the item's tax setting.
* Price lists by customer type (BRS 6.5): a price list marked for a
  customer type (institutional, staff, Ashram department...) is used for
  those customers unless the customer has a price list of their own.
  Bulk pricing is the price list's minimum quantity rules.
* Approved discounts (BRS 6.5): a line discount (Odoo's Disc.% field)
  above the limit set in Sales settings (10% by default) needs a Sales Manager's approval before the order is confirmed. Changing
  the discounts after the approval asks for it again.
* Credit and customer approval come from Master Data (BRS 4.2).
""",
    'author': 'Oskloud',
    'website': 'https://www.oskloud.com',
    'depends': [
        # Customer type, customer and credit approval.
        'santhigiri_masters',
        # MRP on the item.
        'santhigiri_supermarket',
        # Daily Sales & Margin: POS bills that settle a Sales Order count once.
        'pos_sale',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/sale_order_views.xml',
        'views/product_pricelist_views.xml',
        'views/res_config_settings_views.xml',
        'views/daily_sales_views.xml',
        'report/daily_sales_report.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
