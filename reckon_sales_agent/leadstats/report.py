"""Read the Company's own rows and build the Source Analytics numbers. Every query is filtered by Company."""

from __future__ import annotations

import frappe
from frappe.utils import add_days, nowdate

from reckon_sales_agent.constants import USAGE_DISCOVERY
from reckon_sales_agent.leadstats import aggregate, sourcequality
from reckon_sales_agent.leadstats.metrics import (
    JobYield,
    parse_unit_costs,
    yield_dropped,
    zero_yield_queries,
)

MAX_ROWS = 50000
FINISHED = ["Completed", "Failed"]


def unit_costs() -> dict[str, float]:
    """Estimated cost per provider request, per family or connector type, from site config (not customer-editable)."""
    return parse_unit_costs(frappe.conf.get("rsa_provider_unit_costs"))


def _connector_types(company: str) -> dict[str, str]:
    return {c.name: c.connector_type for c in frappe.get_all(
        "Sales Source Connector", filters={"company": company}, fields=["name", "connector_type"], limit=5000)}


def _campaigns(company: str) -> dict[str, dict]:
    return {c.name: c for c in frappe.get_all(
        "Sales Discovery Campaign", filters={"company": company},
        fields=["name", "campaign_name", "source_connector", "status"], limit=5000)}


def _won_leads(leads: list[str]) -> set[str]:
    if not leads:
        return set()
    from reckon_sales_agent.agents.analytics_agent import _deals_by_lead, _won_statuses

    won = _won_statuses()
    return {lead for lead, deals in _deals_by_lead(leads).items() if any(d.status in won for d in deals)}


def _jobs(company: str, since: str) -> list[dict]:
    return frappe.get_all(
        "Sales Discovery Job",
        filters={"company": company, "creation": [">=", since], "status": ["in", FINISHED]},
        fields=["name", "discovery_campaign", "progress_done", "created_count", "duplicate_count", "retry_count"],
        limit=MAX_ROWS)


def yield_report(company: str, days: int = 30, by: str = "source") -> dict:
    since = add_days(nowdate(), -days)
    prospects = frappe.get_all(
        "Sales Prospect", filters={"company": company, "creation": [">=", since]},
        fields=["name", "discovery_campaign", "source_connector", "source_type", "review_status", "qualification_status",
                "contactability", "crm_lead"], limit=MAX_ROWS)
    costs = unit_costs()
    rows = aggregate.build_rows(prospects, _jobs(company, since), _campaigns(company), _connector_types(company),
                                _won_leads([p.crm_lead for p in prospects if p.crm_lead]), costs, by)
    return {"rows": rows, "totals": aggregate.totals(rows), "days": days, "by": by, "costs_configured": bool(costs)}


def query_report(company: str, campaign: str) -> list[dict]:
    """The campaign's current planned searches with what each returned. History is not kept once the plan is rebuilt."""
    doc = frappe.get_doc("Sales Discovery Campaign", campaign)
    if doc.company != company:
        frappe.throw(frappe._("Not found."), frappe.DoesNotExistError)
    rows = [{"keyword": q.keyword, "location": q.location, "status": q.status, "results": q.results or 0,
             "max_results": q.max_results or 0} for q in doc.planned_queries]
    nothing = {id(r) for r in zero_yield_queries(rows)}
    for row in rows:
        row["found_nothing"] = id(row) in nothing
    return rows


def source_history(company: str, limit: int = 12) -> dict[str, list[JobYield]]:
    """Per source, the last finished jobs oldest first, for the yield-drop rule."""
    types, campaigns = _connector_types(company), _campaigns(company)
    jobs = frappe.get_all(
        "Sales Discovery Job", filters={"company": company, "status": "Completed"},
        fields=["discovery_campaign", "progress_done", "created_count", "duplicate_count"],
        order_by="finished_at desc", limit=400)
    out: dict[str, list[JobYield]] = {}
    for job in jobs:  # newest first here
        source = types.get((campaigns.get(job.discovery_campaign) or {}).get("source_connector") or "") or aggregate.UNKNOWN
        bucket = out.setdefault(source, [])
        if len(bucket) < limit:
            bucket.append(JobYield(int(job.progress_done or 0), int(job.created_count or 0) + int(job.duplicate_count or 0)))
    return {source: list(reversed(history)) for source, history in out.items()}


def health(company: str) -> dict:
    """What the alert rules need for one Company: dead letters and sources whose yield dropped."""
    from reckon_sales_agent.leadstats.deadletter import count_failed

    dropped = []
    for source, history in source_history(company).items():
        flag, baseline = yield_dropped(history)
        if flag:
            dropped.append({"source": source, "baseline": baseline})
    return {"dead_letters": count_failed(company), "yield_drops": dropped}


def source_quality_report(company: str, days: int = 30) -> dict:
    """Per source counts (found, approved, rejected, duplicates, valid email, phone) and ledger units. Counts only."""
    since = add_days(nowdate(), -days)
    prospects = frappe.get_all(
        "Sales Prospect", filters={"company": company, "creation": [">=", since]},
        fields=["source_connector", "source_type", "review_status", "email", "email_status", "phone"], limit=MAX_ROWS)
    types, campaigns = _connector_types(company), _campaigns(company)
    ledger = frappe.get_all(
        "Sales Usage Ledger",
        filters={"company": company, "usage_type": USAGE_DISCOVERY, "creation": [">=", since],
                 "reference_doctype": "Sales Discovery Job"},
        fields=["reference_name", "quantity"], limit=MAX_ROWS)
    names = list({r.reference_name for r in ledger if r.reference_name})
    jobs = frappe.get_all("Sales Discovery Job", filters={"company": company, "name": ["in", names]},
                          fields=["name", "discovery_campaign", "duplicate_count"], limit=MAX_ROWS) if names else []
    campaign_source = {n: types.get(c.get("source_connector") or "") or aggregate.UNKNOWN for n, c in campaigns.items()}
    units = sourcequality.units_by_source(ledger, {j.name: j.discovery_campaign for j in jobs}, campaign_source)
    skipped: dict[str, int] = {}
    for j in jobs:
        source = campaign_source.get(j.discovery_campaign or "")
        if source:
            skipped[source] = skipped.get(source, 0) + int(j.duplicate_count or 0)
    rows = sourcequality.build_quality(prospects, types, units, skipped)
    return {"rows": rows, "totals": sourcequality.totals(rows), "days": days, "min_sample": sourcequality.MIN_SAMPLE,
            "unit_label": "usage units"}
