"""Failed planned searches ("dead letters"): list them with the source's reason, and retry one."""

from __future__ import annotations

import time

import frappe
from frappe import _

from reckon_sales_agent.leadstats import breaker
from reckon_sales_agent.providers.routing import family_of

ACTION = "discovery_query_failed"


def parse_reason(summary: str | None) -> tuple[str, str]:
    """(code, message) from the audit line ``row|code|message``; the message may itself contain ``|``."""
    parts = (summary or "").split("|", 2)
    if len(parts) < 3:
        return "source_error", ""
    return parts[1], parts[2]


def _failed_rows(company: str, campaign: str | None = None) -> list[dict]:
    campaigns = frappe.get_all("Sales Discovery Campaign", filters={"company": company, **({"name": campaign} if campaign else {})},
                               fields=["name", "campaign_name", "source_connector"], limit=5000)
    if not campaigns:
        return []
    by_name = {c.name: c for c in campaigns}
    rows = frappe.get_all("Sales Planned Query", filters={"parenttype": "Sales Discovery Campaign", "parent": ["in", list(by_name)],
                                                          "status": "Failed"},
                          fields=["name", "parent", "keyword", "location", "max_results", "idx"], limit=2000)
    return [{**r, "campaign_name": by_name[r.parent].campaign_name, "source_connector": by_name[r.parent].source_connector}
            for r in rows]


def count_failed(company: str) -> int:
    return len(_failed_rows(company))


def list_failed(company: str) -> list[dict]:
    rows = _failed_rows(company)
    reasons: dict[str, tuple[str, str, str]] = {}
    if rows:
        for activity in frappe.get_all("Sales Agent Activity", filters={"company": company, "action": ACTION},
                                       fields=["summary", "creation"], order_by="creation asc", limit=5000):
            row_name = (activity.summary or "").split("|", 1)[0]
            code, message = parse_reason(activity.summary)
            reasons[row_name] = (code, message, str(activity.creation))  # the newest line wins
    out = []
    for r in rows:
        code, message, when = reasons.get(r["name"], ("source_error", "", ""))
        out.append({"id": r["name"], "campaign": r["parent"], "campaign_name": r["campaign_name"], "keyword": r["keyword"],
                    "location": r["location"], "code": code, "reason": message, "failed_on": when})
    return out


def retry_one(company: str, campaign: str, row_name: str) -> dict:
    """Put one failed search back in the plan and queue a run. The caller has checked the user may write the campaign."""
    from reckon_sales_agent.jobs import enqueue_discovery

    doc = frappe.get_doc("Sales Discovery Campaign", campaign)
    if doc.company != company:
        frappe.throw(_("Not found."), frappe.DoesNotExistError)
    row = next((q for q in doc.planned_queries if q.name == row_name), None)
    if row is None or row.status != "Failed":
        frappe.throw(_("That search is not waiting for a retry any more."))
    connector_type = frappe.db.get_value("Sales Source Connector", doc.source_connector, "connector_type") or ""
    provider = family_of(connector_type) or connector_type
    if breaker.status(breaker.load(provider), time.time()) == "open":
        frappe.throw(_("This source keeps failing, so it is paused for a few minutes. Try again a little later."))
    row.db_set("status", "Planned")
    pending = sum(1 for q in doc.planned_queries if q.status == "Planned")
    job = enqueue_discovery(doc)
    return {"job": job, "searches_queued": pending}
