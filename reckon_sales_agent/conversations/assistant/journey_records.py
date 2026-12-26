"""Read-only: one person's records in one Company. Every query filters by the Company.

A person is the conversation's Sales Prospect. Website, Messenger and Instagram visitors type their own email and phone,
so a CRM lead is only treated as theirs when ``trusted_lead`` says so: a typed value never opens someone else's history.
"""

from __future__ import annotations

import json

from reckon_sales_agent.constants import LEAD_SOURCE

# Sources where the person describes themselves. Anything else (discovery, a person's entry, a lead form) was linked by us.
CHAT_SOURCES = ("web_chat", "messenger", "instagram", "whatsapp", "sms", "voice", "email")
PHONE_PROVEN = ("whatsapp", "sms", "voice")     # the channel itself proves the number
PROSPECT_FIELDS = ["name", "company", "business_name", "source_type", "email", "phone", "provenance_json", "crm_lead",
                   "creation", "review_status", "do_not_contact", "crm_organization"]
MEETING_FIELDS = ["name", "status", "starts_on", "slot_options"]


def person(company: str, conversation: str):
    """(prospect, conversation row) of this Company, or None for a missing, foreign, deleted, erased or merged one."""
    import frappe

    conv = frappe.db.get_value("Sales Conversation", {"name": conversation, "company": company},
                               ["name", "prospect", "deleted_on", "erased", "ai_mode"], as_dict=True)
    if not conv or conv.get("deleted_on") or conv.get("erased") or not conv.get("prospect"):
        return None
    prospect = frappe.db.get_value("Sales Prospect", {"name": conv["prospect"], "company": company}, PROSPECT_FIELDS,
                                   as_dict=True)
    if not prospect or prospect.get("review_status") == "Merged":
        return None
    return prospect, conv


def stopped(company: str, prospect) -> bool:
    """Opted out, withdrew consent or blocked: nothing is sold to them and nothing is opened for them."""
    import frappe

    if prospect.get("do_not_contact"):
        return True
    profile = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": prospect["name"]},
                                  ["blocked", "consent_state"], as_dict=True) or {}
    return bool(profile.get("blocked")) or profile.get("consent_state") == "Withdrawn"


def proven_identity(prospect) -> dict:
    """The email or phone the channel itself proved (recorded when the contact was created, never typed later)."""
    try:
        given = json.loads(prospect.get("provenance_json") or "{}")
    except ValueError:
        return {}
    source = prospect.get("source_type")
    if source in PHONE_PROVEN and prospect.get("phone") and "phone" in given:
        return {"phone": prospect["phone"]}
    if source == "email" and prospect.get("email") and "email" in given:
        return {"email": prospect["email"]}
    return {}


def has_crm(doctype: str) -> bool:
    import frappe

    return bool(frappe.db.table_exists(doctype)) and bool(frappe.db.has_column(doctype, "rsa_company"))


def trusted_lead(company: str, prospect, lead: str) -> bool:
    """Whether ``lead`` of this Company may be read and moved on for this person."""
    import frappe

    from reckon_sales_agent.discovery.normalize import normalize_phone

    row = frappe.db.get_value("CRM Lead", {"name": lead, "rsa_company": company},
                              ["name", "email", "mobile_no", "phone", "source", "creation"], as_dict=True)
    if not row:
        return False
    if prospect.get("source_type") not in CHAT_SOURCES:
        return True
    proven = proven_identity(prospect)
    if proven.get("email") and str(row.get("email") or "").lower() == proven["email"].lower():
        return True
    number = normalize_phone(proven.get("phone")) if proven.get("phone") else None
    if number and number in {normalize_phone(row.get("mobile_no")), normalize_phone(row.get("phone"))}:
        return True
    # Otherwise only a lead the Sales Agent opened for this person and nobody else.
    others = frappe.db.exists("Sales Prospect", {"company": company, "crm_lead": lead, "name": ["!=", prospect["name"]],
                                                 "review_status": ["!=", "Merged"]})
    return row.get("source") == LEAD_SOURCE and not others and str(row.get("creation")) >= str(prospect.get("creation"))


def lead_of(company: str, prospect) -> str | None:
    """The person's CRM lead: the linked one if trusted, or an older customer's lead found by the proven email or phone."""
    if not has_crm("CRM Lead"):
        return None
    if prospect.get("crm_lead"):
        return prospect["crm_lead"] if trusted_lead(company, prospect, prospect["crm_lead"]) else None
    proven = proven_identity(prospect)
    if not proven:
        return None
    from reckon_sales_agent.crm_sync import find_existing_lead

    return find_existing_lead(proven, company)


def statuses() -> dict[str, dict]:
    import frappe

    fields = ["name"] + [f for f in ("type", "position") if frappe.db.has_column("CRM Deal Status", f)]
    return {r["name"]: dict(r) for r in frappe.get_all("CRM Deal Status", fields=fields)}


def deals_of(company: str, lead: str | None) -> list[dict]:
    import frappe

    if not lead or not has_crm("CRM Deal"):
        return []
    kinds = statuses()
    out = []
    for row in frappe.get_all("CRM Deal", filters={"rsa_company": company, "lead": lead},
                              fields=["name", "status", "creation", "modified"], order_by="creation asc", limit=50):
        kind = (kinds.get(row["status"]) or {}).get("type") or (row["status"] if row["status"] in ("Won", "Lost") else "Open")
        out.append({"name": row["name"], "status": row["status"], "type": kind, "since": row.get("creation"),
                    "at": row.get("modified")})
    return out


def meetings_of(company: str, prospect: str) -> list[dict]:
    """Meetings with their offered times parsed; times already past are dropped."""
    import frappe
    from frappe.utils import get_datetime, now_datetime

    now = now_datetime()
    out = []
    for row in frappe.get_all("Sales Meeting", filters={"company": company, "prospect": prospect}, fields=MEETING_FIELDS,
                              order_by="creation asc", limit=20):
        slots = [get_datetime(s) for s in json.loads(row.get("slot_options") or "[]")]
        starts = get_datetime(row["starts_on"]) if row.get("starts_on") else None
        status = row.get("status")
        if status == "Booked" and starts and starts < now:
            status = "Past"       # waits for the salesperson to say what happened
        out.append({"name": row["name"], "status": status, "starts_on": starts, "slots": [s for s in slots if s > now]})
    return out


def messages_of(company: str, prospect: str) -> dict:
    """When they first wrote, on which channels, and how often. No message text."""
    import frappe

    rows = frappe.get_all("Sales Chat Message", filters={"company": company, "prospect": prospect, "direction": "In"},
                          fields=["channel", "sent_at"], order_by="sent_at asc", limit=500)
    return {"received": len(rows), "first_at": rows[0]["sent_at"] if rows else None,
            "channels": tuple(dict.fromkeys(r["channel"] for r in rows if r.get("channel")))}
