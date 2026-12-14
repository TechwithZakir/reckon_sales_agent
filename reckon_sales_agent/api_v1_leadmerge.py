"""Lead merge API (Lead Agent sprint LA4): find likely duplicates, preview a merge, merge, undo the last merge.

The Company always comes from the logged-in user's tenant (never from the browser). Every prospect is loaded with
``get_tenant_doc`` (permission check) and the merge service re-checks that both belong to the same Company. Only
plain-language text and names reach the browser, never provider details.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.tenant import get_tenant_doc

MAX_LIST = 20
USER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})


def _company() -> str:
    from reckon_sales_agent.tenant import current_company

    return current_company()


def _require_user() -> None:
    if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & USER_ROLES):
        frappe.throw(_("You do not have access to lead matching."), frappe.PermissionError)


def _doc(company: str, name, label: str, ptype: str):
    """A prospect of the caller's own Company (permission checked; another Company's looks missing)."""
    doc = get_tenant_doc("Sales Prospect", _name(name, label), ptype)
    if doc.company != company:
        frappe.throw(_("Prospect not found."), frappe.DoesNotExistError)
    return doc


def _name(value, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 140:
        frappe.throw(_("Choose a {0}.").format(label))
    return value.strip()


def _fields(prospect) -> dict:
    return {f: prospect.get(f) for f in ("business_name", "city", "address", "website", "domain", "phone",
                                         "normalized_phone", "source_connector", "external_id")}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=3600)
def list_duplicate_candidates(prospect: str, limit: int = 10) -> list[dict]:
    """Likely duplicates of one prospect, best first, each with a confidence and the reasons."""
    _require_user()
    company = _company()
    from reckon_sales_agent.discovery.dedup import find_candidates

    doc = _doc(company, prospect, "prospect", "read")
    found = find_candidates(doc.company, _fields(doc), exclude=doc.name, limit=min(int(limit or 10), MAX_LIST))
    return [c.as_dict() for c in found]


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=3600)
def get_merge_preview(prospect: str, merge_into: str) -> dict:
    """What merging ``prospect`` (the duplicate) into ``merge_into`` would change. Changes nothing."""
    _require_user()
    company = _company()
    from reckon_sales_agent.crm_sync import merge_preview as preview

    _doc(company, merge_into, "prospect to keep", "read")
    _doc(company, prospect, "prospect", "read")
    return preview(_name(prospect, "prospect"), _name(merge_into, "prospect to keep"))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def merge_prospect(prospect: str, merge_into: str, notes: str | None = None) -> dict:
    """Merge a duplicate into the prospect to keep. Returns what was moved; the last merge can be undone."""
    _require_user()
    company = _company()
    from reckon_sales_agent.crm_sync import merge_prospects

    _doc(company, merge_into, "prospect to keep", "write")
    doc = _doc(company, prospect, "prospect", "write")
    log = merge_prospects(doc, merge_into.strip(), (notes or "")[:500] or None)
    return {"survivor": log["survivor"], "duplicate": log["duplicate"], "fields_changed": log["set"],
            "records_moved": {k: len(v) for k, v in log["moved"].items()}, "match": log["match"]}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def undo_merge(prospect: str) -> dict:
    """Undo the latest merge into ``prospect`` (the one that was kept)."""
    _require_user()
    company = _company()
    from reckon_sales_agent.crm_sync import undo_last_merge as undo

    _doc(company, prospect, "prospect", "write")
    return undo(prospect.strip())


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=3600)
def get_last_merge(prospect: str) -> dict | None:
    """The latest merge into this prospect that can still be undone (names and counts only)."""
    _require_user()
    company = _company()
    from reckon_sales_agent.crm_sync import last_merge as latest

    _doc(company, prospect, "prospect", "read")
    log = latest(prospect.strip())
    if not log:
        return None
    return {"duplicate": log["duplicate"], "at": log["at"], "by": log["by"],
            "records_moved": {k: len(v) for k, v in log["moved"].items()}}
