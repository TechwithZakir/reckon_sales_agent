"""Where each contact value of a prospect came from (read-only, Company-scoped)."""

from __future__ import annotations

import json

import frappe
from frappe import _

from reckon_sales_agent.enrichment.explain import explain_provenance
from reckon_sales_agent.tenant import current_company

VIEW_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})


def _require_viewer() -> None:
    if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & VIEW_ROLES):
        frappe.throw(_("You do not have access to lead sources."), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def get_field_origins(prospect: str) -> dict:
    _require_viewer()
    company = current_company()
    row = frappe.db.get_value("Sales Prospect", prospect, ["company", "provenance_json"], as_dict=True)
    if not row or row.company != company:
        frappe.throw(_("Prospect not found."), frappe.DoesNotExistError)
    try:
        data = json.loads(row.provenance_json or "{}")
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    # Older entries did not store the value: show what the prospect holds now.
    columns = [f for f in data if frappe.get_meta("Sales Prospect").has_field(f)]
    current = frappe.db.get_value("Sales Prospect", prospect, columns, as_dict=True) if columns else {}
    return {"rows": explain_provenance(data, current or {})}
