# -*- coding: utf-8 -*-
"""Document numbers carrying the financial year: IND/26-27/0001.

Every Stores document is numbered the same way - a short tag, the financial
year, then a count that restarts each year. ``ir.sequence`` cannot do either
half on its own: every placeholder it understands describes a single calendar
year, so none of them can write "26-27", and the date ranges it creates to
restart a count run January to December. Both are settled here, once, for
every Stores document.

The sequences themselves are therefore shipped with an empty prefix: they
hand out the bare running number and the text around it is put together here.
"""
import logging

from dateutil.relativedelta import relativedelta

from odoo import fields

_logger = logging.getLogger(__name__)

#: The financial year runs April to March, so 21 September 2026 sits in 26-27.
FY_START_MONTH = 4


def financial_year(date):
    """(label, first day, last day) of the financial year holding ``date``."""
    start_year = date.year if date.month >= FY_START_MONTH else date.year - 1
    first = fields.Date.to_date('%04d-%02d-01' % (start_year, FY_START_MONTH))
    last = first + relativedelta(years=1, days=-1)
    label = '%02d-%02d' % (start_year % 100, (start_year + 1) % 100)
    return label, first, last


def sequence_date(record, date_value=None):
    """The date a number is counted against: the document's own date."""
    if date_value:
        return fields.Datetime.context_timestamp(
            record, fields.Datetime.to_datetime(date_value)
        ).date()
    return fields.Date.context_today(record)


def next_number(record, code, tag, date_value=None):
    """``TAG/26-27/0001``, or False to leave the naming to the caller.

    ``record`` only carries the environment, so an empty recordset is fine -
    what matters is that it is already on the right company.
    """
    env = record.env
    seq_date = sequence_date(record, date_value)
    label, first, last = financial_year(seq_date)

    sequences = env['ir.sequence'].sudo()
    sequence = sequences.search([
        ('code', '=', code),
        ('company_id', 'in', [env.company.id, False]),
    ], order='company_id', limit=1)
    if not sequence:
        _logger.warning(
            "Stores: no sequence %s on this database, leaving the number alone",
            code)
        return False

    # The count restarts with the financial year, which means a date range
    # running April to March. Asked for a number without one, Odoo makes a
    # calendar year range instead and the count would reset every January.
    ranges = env['ir.sequence.date_range'].sudo()
    if not ranges.search([
        ('sequence_id', '=', sequence.id),
        ('date_from', '<=', seq_date),
        ('date_to', '>=', seq_date),
    ], limit=1):
        ranges.create({
            'sequence_id': sequence.id,
            'date_from': first,
            'date_to': last,
        })

    number = sequences.next_by_code(code, sequence_date=seq_date)
    return '%s/%s/%s' % (tag, label, number) if number else False
