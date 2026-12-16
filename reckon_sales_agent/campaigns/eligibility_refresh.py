"""Keeps campaign members in step with their prospect (never sends anything).

When a prospect is approved, opts out, is suppressed or gets new contact data, the members of its open campaigns are
re-checked: a person who stopped qualifying is marked Ineligible, one who now qualifies is made Active, and every
member keeps a plain-language reason. The decision is a pure function; the Frappe wrapper only reads and writes members.
"""

from __future__ import annotations

import frappe
from frappe import _

# Fields of a Sales Prospect whose change can alter eligibility.
WATCHED_FIELDS = ("review_status", "do_not_contact", "email", "phone", "website", "sms_consent", "whatsapp_consent",
                  "contactability")
# Members in these states are never touched: they are already contacted, finished or deliberately held back.
FROZEN = ("Completed", "Stopped", "Converted", "Holdout")


def plain_reason(reason: str) -> str:
    """A business-friendly sentence for an engine reason (pure apart from translation). Unknown text is kept."""
    text = (reason or "").strip()
    if text.startswith("Prospect is not approved"):
        return _("Not eligible yet: this person has not been approved.")
    if text.startswith("Marked do-not-contact"):
        return _("Not eligible: this person asked not to be contacted.")
    if text.startswith("On the suppression list"):
        return _("Not eligible: this email, phone or website is on your do-not-contact list.")
    if text.startswith("Data protection"):
        return _("Not eligible: your data-protection rules do not allow contacting this person yet.")
    if text.startswith("The data-protection check"):
        return _("Not eligible for now: the data-protection check could not run.")
    if text.startswith("Reachable by"):
        return _("Eligible: this person can be reached.")
    if text:
        return _("Not eligible: no way to reach this person on this campaign's channels. {0}").format(text)[:300]
    return _("Not eligible.")


def decide(status: str, eligible: bool, reason: str) -> dict:
    """What to do with one member (pure). Returns {"action": "none"|"deactivate"|"reactivate"|"note", "reason": str}."""
    shown = plain_reason(reason)[:300]
    if status in FROZEN:
        return {"action": "none", "reason": ""}
    if status == "Ineligible":
        return {"action": "reactivate", "reason": shown} if eligible else {"action": "note", "reason": shown}
    if not eligible and status in ("Active", "Eligible"):
        return {"action": "deactivate", "reason": shown}
    return {"action": "none", "reason": ""}


def refresh_prospect(prospect_name: str) -> dict:
    """Re-checks the members of one prospect in campaigns that are not completed. Returns counts."""
    from reckon_sales_agent.campaigns.engine import _refresh_metrics, eligibility

    counts = {"checked": 0, "deactivated": 0, "reactivated": 0, "noted": 0}
    prospect = frappe.get_doc("Sales Prospect", prospect_name)
    members = frappe.get_all("Sales Campaign Member", filters={"prospect": prospect.name, "company": prospect.company,
                                                               "status": ["not in", list(FROZEN)]},
                             fields=["name", "campaign", "status", "eligibility_reason"], limit=500)
    touched: set[str] = set()
    for member in members:
        campaign = frappe.get_doc("Sales Campaign", member.campaign)
        if campaign.company != prospect.company or campaign.status == "Completed":
            continue
        counts["checked"] += 1
        ok, engine_reason = eligibility(prospect, campaign)
        plan = decide(member.status, ok, engine_reason)
        if plan["action"] == "none":
            continue
        if plan["action"] == "note":
            if member.eligibility_reason != plan["reason"]:
                frappe.db.set_value("Sales Campaign Member", member.name, "eligibility_reason", plan["reason"])
                counts["noted"] += 1
            continue
        if plan["action"] == "reactivate":
            values = {"status": "Active", "email": prospect.email, "phone": prospect.phone,
                      "crm_lead": prospect.crm_lead, "eligibility_reason": plan["reason"]}
            counts["reactivated"] += 1
        else:
            values = {"status": "Ineligible", "email": None, "phone": None, "eligibility_reason": plan["reason"]}
            counts["deactivated"] += 1
        frappe.db.set_value("Sales Campaign Member", member.name, values)
        touched.add(campaign.name)
    for name in touched:
        _refresh_metrics(name)
    return counts


def refresh_quietly(prospect_name: str) -> None:
    """Safe to call from any place that changes a prospect: a failure is logged and never blocks the caller."""
    try:
        refresh_prospect(prospect_name)
    except Exception:
        frappe.log_error(title="Campaign eligibility refresh failed", reference_doctype="Sales Prospect",
                         reference_name=prospect_name)


def on_prospect_update(doc, method=None) -> None:
    """doc_events hook for Sales Prospect on_update: runs only when a watched field changed."""
    if getattr(doc.flags, "in_insert", False):
        return
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    if before is None or not changed_fields(before.as_dict(), doc.as_dict()):
        return
    frappe.enqueue("reckon_sales_agent.campaigns.eligibility_refresh.refresh_quietly", prospect_name=doc.name,
                   queue="short", enqueue_after_commit=True)


def changed_fields(before: dict, after: dict) -> list[str]:
    """Watched fields whose value changed (pure)."""
    return [f for f in WATCHED_FIELDS if (before.get(f) or None) != (after.get(f) or None)]


def refresh_for_suppression(company: str, entry_type: str, value: str) -> None:
    """After a new do-not-contact entry: re-checks the Company's prospects holding that email, phone or domain."""
    field = {"Email": "email", "Phone": "phone", "Domain": "website"}.get(entry_type)
    if not field or not value:
        return
    op = "like" if field == "website" else "="
    needle = f"%{value}%" if field == "website" else value
    for name in frappe.get_all("Sales Prospect", filters={"company": company, field: [op, needle]}, pluck="name", limit=50):
        refresh_quietly(name)
