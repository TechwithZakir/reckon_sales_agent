"""Conversations API, reports (CA1): overview, by agent, team, label, channel, SLA, CSAT, assistant, CSV export."""

from __future__ import annotations

from typing import Any

import frappe
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.api_v1_conversations import (
    READ_LIMIT,
    _company,
    _require_role,
    default_range,
    respond,
)
from reckon_sales_agent.conversations import permissions, reports

EXPORT_LIMIT = dict(limit=10, seconds=60)


def _range(start: Any, end: Any):
    return default_range(start, end)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view_reports")
def overview(start: str | None = None, end: str | None = None):
    def run():
        c = _company()
        s, e = _range(start, end)
        return reports.overview(c.company, c, s, e)

    return respond(run)


def _dimension(c, dimension: str, start, end):
    def run():
        s, e = _range(start, end)
        return {"items": reports.by_dimension(c.company, c, dimension, s, e)}

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view_reports")
def by_agent(start: str | None = None, end: str | None = None):
    return _dimension(_company(), "agent", start, end)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view_reports")
def by_team(start: str | None = None, end: str | None = None):
    return _dimension(_company(), "team", start, end)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view_reports")
def by_label(start: str | None = None, end: str | None = None):
    return _dimension(_company(), "label", start, end)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view_reports")
def by_channel(start: str | None = None, end: str | None = None):
    return _dimension(_company(), "channel", start, end)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view_reports")
def sla(start: str | None = None, end: str | None = None):
    def run():
        c = _company()
        s, e = _range(start, end)
        return reports.overview(c.company, c, s, e)["sla"]

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view_reports")
def csat(start: str | None = None, end: str | None = None):
    def run():
        c = _company()
        s, e = _range(start, end)
        return reports.overview(c.company, c, s, e)["csat"]

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view_reports")
def assistant(start: str | None = None, end: str | None = None):
    def run():
        c = _company()
        s, e = _range(start, end)
        return reports.assistant_stats(c.company, c, s, e)

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**EXPORT_LIMIT)
@_require_role("view_reports")
def export_csv(dimension: str = "agent", start: str | None = None, end: str | None = None):
    """(M) Rows ready for a CSV file; text cells that could run as a spreadsheet formula are neutralised."""
    def run():
        c = _company()
        permissions.assert_can(c, "export")
        s, e = _range(start, end)
        return {"rows": reports.csv_rows(reports.by_dimension(c.company, c, dimension, s, e))}

    return respond(run)
