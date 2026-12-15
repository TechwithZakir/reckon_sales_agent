"""Hand chosen approved prospects to a campaign (never sends; the campaign's own approval still applies)."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import nowdate

MAX_PER_CALL = 200


def clean_names(names) -> list[str]:
    """Unique, non-empty strings, in order, capped (pure)."""
    out: list[str] = []
    for n in names or []:
        n = str(n or "").strip()
        if n and n not in out:
            out.append(n)
    return out[:MAX_PER_CALL]


def plan_entry(existing: bool, eligible: bool, reason: str, existing_status: str = "") -> dict:
    """What to do with one prospect (pure). A member saved as not eligible is made active once the person qualifies."""
    if existing and eligible and existing_status == "Ineligible":
        return {"action": "reactivate", "reason": reason}
    if existing:
        return {"action": "skip", "reason": "Already in this campaign."}
    return {"action": "add" if eligible else "add_ineligible", "reason": reason}


def _campaign(company: str, name: str):
    campaign = frappe.get_doc("Sales Campaign", name)
    if campaign.company != company:
        frappe.throw(_("Campaign not found."), frappe.DoesNotExistError)
    return campaign


def preview(company: str, campaign_name: str, names) -> list[dict]:
    from reckon_sales_agent.campaigns.engine import eligibility
    from reckon_sales_agent.usage import get_settings

    campaign = _campaign(company, campaign_name)
    settings = get_settings(company)
    rows = []
    for name in clean_names(names):
        row = frappe.db.get_value("Sales Prospect", name, ["company"], as_dict=True)
        if not row or row.company != company:
            rows.append({"prospect": name, "action": "skip", "reason": "Prospect not found."})
            continue
        prospect = frappe.get_doc("Sales Prospect", name)
        member = frappe.db.get_value("Sales Campaign Member", {"idempotency_key": f"{campaign.name}:{name}"}, ["name", "status"], as_dict=True)
        ok, reason = eligibility(prospect, campaign, settings)
        rows.append({"prospect": name, "business_name": prospect.business_name,
                     **plan_entry(bool(member), ok, reason, member.status if member else "")})
    return rows


def enroll(company: str, campaign_name: str, names) -> dict:
    """Adds eligible prospects as campaign members. Ineligible ones are recorded as such, so the reason is visible."""
    from reckon_sales_agent.campaigns.engine import _refresh_metrics, _require_reapproval
    from reckon_sales_agent.usage import log_activity

    campaign = _campaign(company, campaign_name)
    if campaign.get("pilot_mode"):
        frappe.throw(_("This campaign is a pilot. Add people through its own audience so the pilot limits and hold-out apply."))
    if campaign.status == "Completed":
        frappe.throw(_("This campaign is finished."))
    plan = preview(company, campaign_name, names)
    added = ineligible = 0
    for item in plan:
        if item["action"] == "reactivate":
            prospect = frappe.get_doc("Sales Prospect", item["prospect"])
            frappe.db.set_value("Sales Campaign Member", {"idempotency_key": f"{campaign.name}:{prospect.name}"}, {
                "status": "Active", "email": prospect.email, "phone": prospect.phone,
                "crm_lead": prospect.crm_lead, "eligibility_reason": item["reason"][:300]})
            added += 1
            continue
        if item["action"] not in ("add", "add_ineligible"):
            continue
        ok = item["action"] == "add"
        prospect = frappe.get_doc("Sales Prospect", item["prospect"])
        frappe.get_doc({
            "doctype": "Sales Campaign Member", "company": company, "campaign": campaign.name, "prospect": prospect.name,
            "crm_lead": prospect.crm_lead, "audience": campaign.get("audience") or None,
            "email": prospect.email if ok else None, "phone": prospect.phone if ok else None,
            "status": "Active" if ok else "Ineligible", "eligibility_reason": item["reason"][:300],
            "next_action_on": campaign.start_date or nowdate(), "idempotency_key": f"{campaign.name}:{prospect.name}",
            "unsubscribe_token": frappe.generate_hash(length=32),
        }).insert(ignore_permissions=True)
        added += ok
        ineligible += not ok
    _refresh_metrics(campaign.name)
    total = frappe.db.count("Sales Campaign Member", {"campaign": campaign.name})
    if campaign.get("approved_audience_size") and total > campaign.approved_audience_size:
        _require_reapproval(campaign, f"People were added by hand: {campaign.approved_audience_size} approved, now {total}.")
    log_activity(company, "campaign_handoff", campaign, f"{added} prospects handed to the campaign, {ineligible} not eligible")
    return {"added": added, "not_eligible": ineligible, "skipped": len(plan) - added - ineligible, "rows": plan}
