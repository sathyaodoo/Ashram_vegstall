# -*- coding: utf-8 -*-
"""Shared test helpers."""


def scope_out_institution_rules(company):
    """In a database that also runs the Hospital modules, their receipt QC
    gate and PO approval apply to every company unless santhigiri_company_scope
    switches them off for it. Tests run in the database's main company (the
    Hospital, on a copy of live), so switch them off there for the test.
    """
    if 'hide_institution_fields' in company._fields:
        company.sudo().hide_institution_fields = True
