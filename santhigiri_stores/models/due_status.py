# -*- coding: utf-8 -*-
"""Shared "is this line late?" rule for the Indent and the Requisition.

Both documents ask for an item by a date, so the colour of the Due Date
column has to mean the same thing on either screen.
"""
from odoo import fields

#: A line turns amber this many days before its due date, while there is
#: still time to raise a purchase order or issue the material.
DUE_SOON_DAYS = 3

DUE_STATUS_SELECTION = [
    ('overdue', 'Overdue'),
    ('due_soon', 'Due Soon'),
    ('upcoming', 'Upcoming'),
]


def compute_due_status(lines):
    """Set ``date_status`` on every line of ``lines``.

    A line without a due date keeps no status at all, so an empty cell is
    never coloured.
    """
    today = fields.Date.context_today(lines)
    for line in lines:
        if not line.date_required:
            line.date_status = False
        elif line.date_required < today:
            line.date_status = 'overdue'
        elif (line.date_required - today).days <= DUE_SOON_DAYS:
            line.date_status = 'due_soon'
        else:
            line.date_status = 'upcoming'
