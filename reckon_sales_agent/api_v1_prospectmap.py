"""Coverage view API (sprint MAP1): counts of the Company's prospects by city and business type, and the cities its
campaigns search that have few prospects. Read-only; the Company comes from the logged-in user's tenant."""

from __future__ import annotations

import frappe
from frappe import _

from reckon_sales_agent.prospectmap import aggregate
from reckon_sales_agent.tenant import current_company

VIEW_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})
MAX_ROWS = 20000
STATUS_CHOICES = frozenset({"Pending", "Approved", "Deferred", "Rejected"})


def _require_viewer() -> None:
    if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & VIEW_ROLES):
        frappe.throw(_("You do not have access to the coverage view."), frappe.PermissionError)


def _coverage(company: str, review_status: str | None) -> dict:
    from reckon_sales_agent.discovery.planner import split_lines

    filters = {"company": company, "review_status": ["!=", "Merged"]}
    if review_status in STATUS_CHOICES:
        filters["review_status"] = review_status
    rows = frappe.get_all("Sales Prospect", filters=filters, fields=["city", "industry", "review_status", "fit_score"],
                          limit=MAX_ROWS)
    places: list[str] = []
    for text in frappe.get_all("Sales Discovery Campaign", filters={"company": company}, pluck="locations", limit=200):
        places.extend(split_lines(text))
    result = aggregate.build_coverage([dict(r) for r in rows], places)
    result["capped"] = len(rows) >= MAX_ROWS
    return result


@frappe.whitelist(methods=["GET"])
def get_coverage(review_status: str | None = None) -> dict:
    _require_viewer()
    return _coverage(current_company(), review_status)


@frappe.whitelist(methods=["GET"])
def get_coverage_csv(review_status: str | None = None) -> str:
    _require_viewer()
    return aggregate.to_csv(_coverage(current_company(), review_status))
