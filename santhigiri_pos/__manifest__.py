# -*- coding: utf-8 -*-
{
    'name': 'POS Controls',
    'version': '19.0.1.0.0',
    'category': 'Sales/Point of Sale',
    'summary': 'Reasons for discounts, complimentary items, price overrides, '
               'refunds and voids; payment references; credit limit at the counter',
    'description': """
POS Controls - Santhigiri (BRS section 7)
=========================================

Odoo 19 Community core only. For every counter (Restaurant, Supermarket).

* Reasons (client: reason only, no manager PIN): at Payment the cashier
  gives a reason for each line with a discount above the counter's limit,
  a complimentary item (100% discount) or a changed price. A refund asks
  for its reason when it starts. Cancelling items already sent to the
  kitchen, or deleting an order that has them, asks for a reason first.
* POS Control Log (Point of Sale > Reporting): who, when, which counter,
  item, value given away and the reason.
* Settlement reference: payment methods marked *Ask Reference* (Card,
  UPI) take the slip / UPI reference before the order is validated;
  shown on the order's payments for reconciliation.
* Customer Account (credit) at the counter: Institutional / Ashram
  customers must be approved, and the sale must stay within the
  customer's credit limit (including credit sales in open sessions).
* Points scheme (Odoo loyalty): a reward can need a minimum bill and be
  used once per bill; points can be whole points only, and order types
  (Swiggy / Zomato) can be left out of the scheme.
* Advance orders, all in the POS (no Sales Order): ring up the items, then
  Actions > *Advance Order*: customer, delivery date and the advance, paid
  now. On delivery, Actions > *Advance Orders* loads the items less the
  advance and the customer pays the balance; *Cancel* refunds the advance
  with a reason. The advance sits in *Advance from Customers* (a liability)
  until delivery; GST is on the items when delivered. Point of Sale >
  Orders > Advance Orders; Reporting > Advance Orders: Items to Make.
* One sales journal per counter: scripts/setup_pos_controls.py (also sets Ask Reference on Card / UPI).
""",
    'author': 'Oskloud',
    'website': 'https://www.oskloud.com',
    'depends': [
        'point_of_sale',
        # Cashier on the order (PIN login).
        'pos_hr',
        # Customer type and approval for credit customers.
        'santhigiri_masters',
        # Points scheme: minimum bill, once per bill, whole points.
        'pos_loyalty',
        # India bills (GST header, HSN): the advance receipt turns its
        # "Tax Invoice" header off, so load after it.
        'l10n_in_pos',
        # OTP by SMS to redeem loyalty points.
        'sms',
    ],
    'data': [
        'security/ir.model.access.csv',
        'data/pos_control_reason_data.xml',
        'data/advance_order_data.xml',
        'data/loyalty_expiry_data.xml',
        'data/advance_notify_data.xml',
        'views/pos_control_views.xml',
        'views/pos_discount_views.xml',
        'views/pos_views.xml',
        'views/loyalty_views.xml',
        'views/pos_advance_order_views.xml',
        'views/advance_notify_views.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'santhigiri_pos/static/src/app/**/*',
        ],
        'web.assets_tests': [
            'santhigiri_pos/static/tests/tours/**/*',
        ],
    },
    'installable': True,
    'license': 'LGPL-3',
}
