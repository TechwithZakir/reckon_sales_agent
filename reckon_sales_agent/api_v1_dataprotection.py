"""Data protection API (sprint DP1): the Company's policy, a prospect's classification and outreach check, erasure
requests and the log of erasures.

The Company always comes from the logged-in user's tenant (``current_company``); no argument accepts one. Reading is
open to Sales Agent roles; saving the policy and erasing need an approver role (admin, manager). Responses hold
plain-language text and masked values only.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.constants import APPROVER_ROLES
from reckon_sales_agent.dataprotection import service
from reckon_sales_agent.dataprotection.policy import NOTICE_BN, NOTICE_EN
from reckon_sales_agent.tenant import current_company

VIEW_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})


def _require_viewer() -> None:
    if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & VIEW_ROLES):
        frappe.throw(_("You do not have access to data protection."), frappe.PermissionError)


def _require_approver() -> None:
    if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & APPROVER_ROLES):
        frappe.throw(_("Only Sales Agent admins and managers can do this."), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def get_policy() -> dict:
    _require_viewer()
    company = current_company()
    return {"policy": service.load_policy(company).to_dict(),
            "defaults": {"notice_en": NOTICE_EN, "notice_bn": NOTICE_BN},
            "can_edit": bool(frappe.session.user == "Administrator" or set(frappe.get_roles()) & APPROVER_ROLES)}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def save_policy(policy=None) -> dict:
    _require_approver()
    company = current_company()
    data = json.loads(policy) if isinstance(policy, str) else (policy or {})
    if not isinstance(data, dict):
        frappe.throw(_("The policy is not valid."))
    return {"policy": service.save_policy(company, data).to_dict()}


@frappe.whitelist(methods=["GET"])
def get_classification(prospect: str) -> dict:
    _require_viewer()
    return service.classify_prospect(current_company(), str(prospect))


@frappe.whitelist(methods=["GET"])
def get_outreach_check(prospect: str, notice_ready=0) -> dict:
    _require_viewer()
    return service.check_outreach(current_company(), str(prospect), notice_ready=bool(int(notice_ready or 0)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def erase_prospect(prospect: str, reason: str = "", full=0, confirm: str = "") -> dict:
    """Erases a prospect's personal data. ``confirm`` must repeat the prospect id so a stray click cannot do it."""
    _require_approver()
    company = current_company()
    if str(confirm).strip() != str(prospect).strip():
        frappe.throw(_("Type the prospect ID to confirm the erasure."))
    result = service.erase_prospect(company, str(prospect), reason=(reason or _("Requested by the person"))[:140],
                                    full=bool(int(full or 0)), requested_by=frappe.session.user)
    frappe.db.commit()
    return result


@frappe.whitelist(methods=["GET"])
def get_erasure_log() -> list[dict]:
    _require_viewer()
    return service.erasure_log(current_company())
