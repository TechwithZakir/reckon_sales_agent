"""Hand approved prospects to a campaign (Company-scoped; nothing is sent)."""

from __future__ import annotations

import json

import frappe
from frappe import _

from reckon_sales_agent.campaigns import handoff
from reckon_sales_agent.tenant import current_company

APPROVE_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser",
                           "System Manager"})
VIEW_ROLES = APPROVE_ROLES | {"Reckon Sales Agent User"}


def _has(roles) -> bool:
    return frappe.session.user == "Administrator" or bool(set(frappe.get_roles()) & roles)


def _require_viewer() -> None:
    if not _has(VIEW_ROLES):
        frappe.throw(_("You do not have access to campaigns."), frappe.PermissionError)


def _require_approver() -> None:
    if not _has(APPROVE_ROLES):
        frappe.throw(_("Only a manager can add people to a campaign."), frappe.PermissionError)


def _names(prospects) -> list[str]:
    if isinstance(prospects, str):
        try:
            prospects = json.loads(prospects)
        except ValueError:
            prospects = [p for p in prospects.split(",")]
    return handoff.clean_names(prospects if isinstance(prospects, list) else [])


@frappe.whitelist(methods=["GET"])
def get_handoff_preview(campaign: str, prospects) -> dict:
    _require_viewer()
    company = current_company()
    return {"rows": handoff.preview(company, campaign, _names(prospects))}


@frappe.whitelist(methods=["POST"])
def hand_off_prospects(campaign: str, prospects) -> dict:
    _require_approver()
    company = current_company()
    return handoff.enroll(company, campaign, _names(prospects))
