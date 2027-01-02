"""Keeps the campaign counts and CRM suggestion on each Sales Prospect up to date.

The numbers are derived data: they are rebuilt from campaign members, messages, events and inbox messages, so a
refresh is always safe to repeat. It runs hourly and when someone opens "All leads and contacts"; it never touches
sending. Every query is limited to one Company.
"""

from __future__ import annotations

import frappe
from frappe.utils import now_datetime

from reckon_sales_agent.campaigns import readiness
from reckon_sales_agent.campaigns.suppression import value_hash

BATCH = 300
ROW_LIMIT = 100000

# Stats key -> field on Sales Prospect.
FIELDS = {"campaigns": "campaigns_count", "sent": "messages_sent", "opened": "messages_opened",
          "clicked": "messages_clicked", "replied": "replies_count"}
PROSPECT_FIELDS = ["name", "fit_score", "do_not_contact", "contactability", "crm_lead", "review_status", "email",
                   "phone", "website", "crm_readiness", "crm_score", "readiness_reason", *FIELDS.values()]


def _suppressed_hashes(company: str) -> set[str]:
    # Any active entry counts, whatever channel it is for: such a person is not suggested for the CRM.
    return set(frappe.get_all("Sales Suppression Entry", filters={"company": company, "active": 1},
                              pluck="value_hash", limit=ROW_LIMIT))


def _on_list(row, hashes: set[str]) -> bool:
    values = [("Email", row.email), ("Domain", (row.email or "").split("@")[-1]), ("Phone", row.phone),
              ("Domain", row.website)]
    return any(value_hash(kind, value) in hashes for kind, value in values if value)


def _grouped(doctype: str, company: str, names: list[str], fields: list[str], **filters) -> dict[str, list]:
    rows = frappe.get_all(doctype, filters={"company": company, "prospect": ["in", names], **filters},
                          fields=["prospect", *fields], limit=ROW_LIMIT)
    out: dict[str, list] = {}
    for row in rows:
        out.setdefault(row.prospect, []).append(row)
    return out


def _refresh_batch(company: str, rows: list, hashes: set[str]) -> int:
    names = [row.name for row in rows]
    members = _grouped("Sales Campaign Member", company, names, ["campaign", "status", "reply_classification"])
    messages = _grouped("Sales Outreach Message", company, names, ["name", "status", "channel", "sent_on"])
    inbound = _grouped("Sales Chat Message", company, names, ["text", "creation as at"], direction="In")
    prospect_of = {m.name: prospect for prospect, sent in messages.items() for m in sent}
    events: dict[str, list] = {}
    if prospect_of:
        for event in frappe.get_all("Sales Communication Event",
                                    filters={"company": company, "message": ["in", list(prospect_of)],
                                             "event_type": ["in", list(readiness.EVENT_TYPES)]},
                                    fields=["event_type", "message"], limit=ROW_LIMIT):
            events.setdefault(prospect_of[event.message], []).append(event)

    changed = 0
    for row in rows:
        stats = readiness.campaign_stats(members.get(row.name, []), messages.get(row.name, []),
                                         events.get(row.name, []), inbound.get(row.name, []))
        result = readiness.assess(
            stats, fit_score=row.fit_score, in_crm=bool(row.crm_lead), review_status=row.review_status,
            do_not_contact=bool(row.do_not_contact) or row.contactability == "Suppressed" or _on_list(row, hashes))
        values = {field: stats[key] for key, field in FIELDS.items()}
        values.update({"crm_score": result["score"], "crm_readiness": result["suggestion"],
                       "readiness_reason": result["reason"]})
        if any(row.get(field) != value for field, value in values.items()):
            # Derived values only: "modified" is left alone so the list order does not jump around.
            frappe.db.set_value("Sales Prospect", row.name, {**values, "engagement_checked_on": now_datetime()},
                                update_modified=False)
            changed += 1
    return changed


def refresh_prospects(company: str, names: list[str] | None = None, commit: bool = False) -> int:
    """Recalculate for one Company (or some of its prospects). Returns how many records changed."""
    filters = {"company": company}
    if names is not None:
        filters["name"] = ["in", names or [""]]
    hashes = _suppressed_hashes(company)
    changed = start = 0
    while True:
        rows = frappe.get_all("Sales Prospect", filters=filters, fields=PROSPECT_FIELDS, order_by="name asc",
                              start=start, page_length=BATCH)
        if rows:
            changed += _refresh_batch(company, rows, hashes)
            if commit:
                frappe.db.commit()
        if len(rows) < BATCH:
            return changed
        start += BATCH


def companies_with_prospects() -> list[str]:
    return [c for c in frappe.get_all("Sales Prospect", pluck="company", distinct=True) if c]


def refresh_all() -> None:
    """Hourly. One Company failing must not stop the others."""
    for company in companies_with_prospects():
        try:
            refresh_prospects(company, commit=True)
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="Sales Agent CRM readiness refresh failed")
