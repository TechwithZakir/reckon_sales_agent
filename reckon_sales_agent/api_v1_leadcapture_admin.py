"""Save to Reckon: the two manager-only helpers of the token page (sprint LC4).

``set_enabled`` writes the Company setting ``leadcapture_enabled``; ``usage`` shows today's use against the limits.
The Company is the session user's own and is never read from the request. Everything else the page needs is in
``api_v1_leadcapture`` (``status``, ``issue_token``, ``list_tokens``, ``revoke_token``, ``revoke_all``).
"""

from __future__ import annotations

import time

import frappe
from frappe import _

from reckon_sales_agent.constants import USAGE_DISCOVERY
from reckon_sales_agent.leadcapture import limits as limit_rules
from reckon_sales_agent.leadcapture import scopes as scope_rules
from reckon_sales_agent.leadcapture import service
from reckon_sales_agent.tenant import current_company, get_tenant_doc
from reckon_sales_agent.usage import get_limit, get_used, log_activity


def _require_manager() -> None:
    if frappe.session.user == "Guest" or not scope_rules.may_manage(frappe.get_roles()):
        frappe.throw(_("Ask a Sales Agent admin or manager to do this."), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def set_enabled(enabled: int = 0) -> dict:
    """Switch the browser extension on or off for the whole Company (managers only)."""
    _require_manager()
    company = current_company()
    value = 1 if str(enabled).lower() in ("1", "true", "yes") else 0
    doc = get_tenant_doc("Sales Agent Settings", company, "write")
    doc.leadcapture_enabled = value
    doc.save()
    log_activity(company, "leadcapture_switched_on" if value else "leadcapture_switched_off", None,
                 "Save to Reckon browser extension " + ("allowed" if value else "switched off"))
    return {"enabled": bool(value)}


@frappe.whitelist(methods=["GET"])
def get_usage() -> dict:
    """Today's and this hour's counters for the Company against its limits, and the plan quota (managers only)."""
    _require_manager()
    company = current_company()
    limits = limit_rules.merged_limits((frappe.conf or {}).get("leadcapture_limits"))["company"]
    ts = time.time()
    counters = service.counters()
    hour = int(ts // limit_rules.HOUR)
    day = int(ts // limit_rules.DAY)
    rows = {}
    for kind in ("capture", "resolve", "request"):
        per_hour, per_day = limits[kind]
        rows[kind] = {"hour_used": counters.get(f"lc:company:{company}:{kind}:h:{hour}"), "hour_limit": per_hour,
                      "day_used": counters.get(f"lc:company:{company}:{kind}:d:{day}"), "day_limit": per_day}
    return {"limits": rows, "quota": {"used": get_used(company, USAGE_DISCOVERY), "limit": get_limit(company, USAGE_DISCOVERY)}}
