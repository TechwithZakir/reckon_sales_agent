"""Operations Dashboard API (design 16): the numbers behind the dashboard, read-only.

* System Manager (platform staff): the whole site.
* Reckon Sales Agent Admin / Manager: their own Company only; site-wide sections (queue, other tenants' cost, release)
  are left out. Everyone else is refused.

The Company is resolved on the server and no argument accepts one. Nothing here returns prompts, file names, tokens,
Drive ids or customer content: counts, ages and costs only.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.tenant import current_company

MANAGER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager"})
PLATFORM_ROLES = frozenset({"System Manager"})


def _roles() -> set[str]:
    return set(frappe.get_roles())


def _is_platform() -> bool:
    return frappe.session.user == "Administrator" or bool(_roles() & PLATFORM_ROLES)


def _is_manager() -> bool:
    return bool(_roles() & MANAGER_ROLES)


def _require_viewer() -> None:
    if not (_is_platform() or _is_manager()):
        frappe.throw(_("Ask a Sales Agent admin or manager to open the Operations Dashboard."), frappe.PermissionError)


def _view(snapshot_company: str | None) -> dict:
    from reckon_sales_agent.observability.alerts import evaluate, thresholds_from
    from reckon_sales_agent.observability.metrics import collect

    snapshot = collect(snapshot_company)
    alerts = evaluate(snapshot, thresholds_from(frappe.conf.get("rsa_alert_thresholds")))
    return {"scope": "platform" if snapshot_company is None else "company", "company": snapshot_company or "",
            "snapshot": snapshot.to_dict(),
            "alerts": [{"code": a.code, "severity": a.severity, "message": a.message, "action": a.action} for a in alerts]}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=300)
def get_dashboard() -> dict:
    """The dashboard numbers and the alerts that apply right now."""
    _require_viewer()
    return _view(None if _is_platform() else current_company())
