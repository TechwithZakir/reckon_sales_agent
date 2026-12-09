"""Guards shared by the Media DocType controllers (imports Frappe: not loaded by the pure unit tests)."""

import frappe
from frappe import _

from reckon_sales_agent.tenant import current_company, is_system_actor


def resolve_company(doc) -> None:
    """The Company comes from the server: the session's tenant for people, the caller's for the system."""
    if not doc.company and not is_system_actor():
        doc.company = current_company()
    if not doc.company:
        frappe.throw(_("Company is required."), frappe.ValidationError)


def same_company(doc, doctype: str, name: str | None, label: str) -> None:
    if name and frappe.db.get_value(doctype, name, "company") != doc.company:
        frappe.throw(_("{0} belongs to another Company.").format(label), frappe.PermissionError)
