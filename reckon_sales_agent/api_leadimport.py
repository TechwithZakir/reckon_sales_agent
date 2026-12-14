"""Lead import v2 endpoints (Capture Studio, Import tab): one path for a CSV file or a shared Google Sheet.

Importing needs a Sales Agent admin or manager, because it adds people to the review queue. The Company is always the
session user's own; nothing the browser sends can name another one.
"""

from __future__ import annotations

import json

import frappe
from frappe import _

from reckon_sales_agent.api_studio import _can_manage
from reckon_sales_agent.leadimport import service
from reckon_sales_agent.tenant import current_company, get_tenant_doc
from reckon_sales_agent.usage import assert_entitled


def _require_manager() -> None:
    if not _can_manage():
        frappe.throw(_("Ask a Sales Agent admin or manager to do this."), frappe.PermissionError)


def _json(value, default):
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value) if value else default
    except ValueError:
        frappe.throw(_("That request is not valid."))


@frappe.whitelist(methods=["POST"])
def preview(csv_text: str = "", sheet_url: str = "", mapping=None, options=None) -> dict:
    """Read the file or sheet and say what an import would do. Nothing is saved."""
    _require_manager()
    company = current_company()
    assert_entitled(company)
    text = service.read_source(csv_text, sheet_url)
    result = service.preview(company, text, _json(mapping, None) or None, _json(options, {}))
    if (sheet_url or "").strip():
        result["csv_text"] = text  # the page sends it back on start, so the file cannot change between preview and import
    return result


@frappe.whitelist(methods=["POST"])
def start(csv_text: str, mapping, options=None) -> str:
    _require_manager()
    company = current_company()
    assert_entitled(company)
    opts = _json(options, {})
    cols = _json(mapping, [])
    if opts.get("mode") == "people":
        return service.start_people(company, frappe.session.user, csv_text, cols, opts)
    return service.start(company, frappe.session.user, csv_text, cols, opts)


@frappe.whitelist()
def status(job: str) -> dict:
    get_tenant_doc("Sales Import Job", job, "read")
    return service.status(job)


@frappe.whitelist(methods=["POST"])
def resume(job: str) -> str:
    _require_manager()
    company = current_company()
    assert_entitled(company)
    return service.resume(company, frappe.session.user, job)


@frappe.whitelist(methods=["POST"])
def discard(job: str) -> None:
    _require_manager()
    get_tenant_doc("Sales Import Job", job, "write")
    service.discard(current_company(), job)


@frappe.whitelist()
def error_file(job: str) -> dict:
    get_tenant_doc("Sales Import Job", job, "read")
    return service.error_file(job)
