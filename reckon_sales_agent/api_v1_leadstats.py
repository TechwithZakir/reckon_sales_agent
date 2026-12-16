"""Lead source analytics API (Lead Agent sprint LA3): yield, cost, and failed searches.

The Company is resolved on the server (``current_company``); no argument accepts one. Responses carry counts, rates and
estimated costs only: no tokens, keys, provider URLs or lead contact details. Reading needs a Sales Agent role; retrying a
failed search needs write permission on the campaign and an active subscription.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.tenant import current_company, get_tenant_doc

VIEW_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})
PERIODS = (7, 30, 90, 180)


def _require_viewer() -> None:
    if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & VIEW_ROLES):
        frappe.throw(_("Ask a Sales Agent admin to give you access to Sales Analytics."), frappe.PermissionError)


def _days(days) -> int:
    try:
        value = int(days)
    except (TypeError, ValueError):
        value = 30
    return min(PERIODS, key=lambda p: abs(p - value))


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=300)
def get_overview(days: int = 30, by: str = "source") -> dict:
    """Yield and estimated cost per source (or per campaign), plus what needs attention."""
    from reckon_sales_agent.leadstats import breaker, deadletter, report
    from reckon_sales_agent.providers.routing import FAMILIES

    _require_viewer()
    company = current_company()
    data = report.yield_report(company, _days(days), "campaign" if by == "campaign" else "source")
    data["attention"] = {
        "dead_letters": deadletter.count_failed(company),
        "yield_drops": report.health(company)["yield_drops"],
        "paused_sources": breaker.open_providers(list(FAMILIES)),
    }
    return data


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=300)
def get_source_quality(days: int = 30) -> dict:
    """Per source: found, approved, rejected, duplicate, valid-email and phone counts, approval rate, ledger units per
    approved lead and a plain "worth keeping" sentence. Counts only: no lead details are returned."""
    from reckon_sales_agent.leadstats import report

    _require_viewer()
    company = current_company()
    return report.source_quality_report(company, _days(days))


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=300)
def get_queries(campaign: str) -> list[dict]:
    """The campaign's planned searches and what each returned."""
    from reckon_sales_agent.leadstats import report

    _require_viewer()
    company = current_company()
    get_tenant_doc("Sales Discovery Campaign", campaign, "read")
    return report.query_report(company, campaign)


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=300)
def list_failed_queries() -> list[dict]:
    """Searches that failed after every retry, with the source's reason."""
    from reckon_sales_agent.leadstats import deadletter

    _require_viewer()
    return deadletter.list_failed(current_company())


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=300)
def retry_query(campaign: str, row: str) -> dict:
    """Retry one failed search."""
    from reckon_sales_agent.leadstats import deadletter
    from reckon_sales_agent.usage import assert_entitled, log_activity

    _require_viewer()
    company = current_company()
    doc = get_tenant_doc("Sales Discovery Campaign", campaign, "write")
    if doc.company != company:
        frappe.throw(_("Not found."), frappe.DoesNotExistError)
    assert_entitled(company)
    result = deadletter.retry_one(company, campaign, row)
    log_activity(company, "discovery_query_retried", doc, row)
    return result
