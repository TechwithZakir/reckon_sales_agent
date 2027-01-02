"""CRM readiness on "All leads and contacts": refresh the numbers, move chosen people to the CRM, show duplicates.

The Company always comes from the server (the record, or the signed-in user), never from the browser:
each call works on the signed-in user's Company only.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.api import _names
from reckon_sales_agent.api_v1_leadqueue import _quiet, _require_viewer
from reckon_sales_agent.campaigns import readiness, readiness_service
from reckon_sales_agent.tenant import current_company, get_tenant_doc
from reckon_sales_agent.usage import assert_entitled

REFRESH_EVERY = 60  # seconds between two refreshes of one Company
DUPLICATE_LIMIT = 20000


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=600, seconds=3600)
def refresh() -> dict:
    _require_viewer()
    company = current_company()
    key = f"rsa_readiness_refresh::{company}"
    if frappe.cache().get_value(key):
        return {"changed": 0}
    frappe.cache().set_value(key, 1, expires_in_sec=REFRESH_EVERY)
    return {"changed": readiness_service.refresh_prospects(company)}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def move_to_crm(prospects) -> dict:
    """Create or link a CRM lead for each chosen prospect. A person chooses them; nothing here runs by itself.

    Each one is checked again now, so a person who opted out a minute ago is not moved.
    """
    from reckon_sales_agent.crm_sync import sync_to_crm

    _require_viewer()
    company = current_company()
    assert_entitled(company)
    docs = [get_tenant_doc("Sales Prospect", name, "write") for name in dict.fromkeys(_names(prospects))]
    names = [doc.name for doc in docs if doc.company == company]
    readiness_service.refresh_prospects(company, names)

    moved, skipped = [], []
    for doc in docs:
        doc.reload()
        reason = None
        if doc.company != company:
            reason = _("It belongs to another Company.")
        elif doc.crm_lead:
            reason = _("Already in the CRM.")
        elif doc.crm_readiness == readiness.DO_NOT_CONTACT:
            reason = _("Must not be contacted.")
        elif doc.crm_readiness == readiness.SET_ASIDE:
            reason = _("Rejected or merged.")
        elif doc.review_status != "Approved":
            reason = _("Approve it first.")
        if not reason:
            frappe.db.savepoint("rsa_move_to_crm")
            try:
                if not _quiet(sync_to_crm, doc):
                    reason = _("The business name is not confirmed yet. Research the website first.")
            except frappe.ValidationError as exc:
                frappe.db.rollback(save_point="rsa_move_to_crm")
                reason = str(exc) or _("It could not be added.")
            except Exception:
                frappe.db.rollback(save_point="rsa_move_to_crm")
                frappe.log_error(title="Sales Agent move to CRM failed")
                reason = _("It could not be added. Your administrator can see why in the error log.")
        row = {"name": doc.name, "business_name": doc.business_name}
        if reason:
            skipped.append({**row, "reason": reason})
        else:
            moved.append(row)
    readiness_service.refresh_prospects(company, names)
    return {"moved": moved, "skipped": skipped}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=3600)
def list_duplicates() -> list[dict]:
    """Records that look like the same person or business. Only lists them; nothing is changed."""
    _require_viewer()
    rows = frappe.get_list("Sales Prospect", filters={"company": current_company()},
                           fields=["name", "business_name", "email", "normalized_phone", "normalized_name",
                                   "merged_into"], limit_page_length=DUPLICATE_LIMIT)
    return readiness.duplicate_groups(rows)
