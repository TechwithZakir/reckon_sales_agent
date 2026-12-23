"""Media autopilot API: read the setting and history, save it, stop it.

The Company is resolved on the server. Reading is for Sales Agent users; saving and stopping are for admins and
managers, the same people who may approve media (the service checks the permission again).
Endpoints (``/api/method/reckon_sales_agent.api_v1_autopilot.``): ``get_autopilot`` GET, ``save_autopilot`` POST,
``stop_autopilot`` POST.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.contracts import PermissionDenied, SalesAgentError

MANAGER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser",
                           "System Manager"})
USER_ROLES = frozenset(MANAGER_ROLES | {"Reckon Sales Agent User"})


def default_autopilot_service():
    from reckon_sales_agent.media.autopilot_frappe import build

    return build()


def _company() -> str:
    from reckon_sales_agent.tenant import current_company

    return current_company()


def _user() -> str:
    return frappe.session.user


def _is_manager() -> bool:
    return _user() == "Administrator" or bool(set(frappe.get_roles()) & MANAGER_ROLES)


def _require_user() -> None:
    if not (_is_manager() or set(frappe.get_roles()) & USER_ROLES):
        frappe.throw(_("You do not have access to Media Studio."), frappe.PermissionError)


def _require_manager() -> None:
    if not _is_manager():
        frappe.throw(_("Ask a Sales Agent admin or manager to do this."), frappe.PermissionError)


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as exc:
        frappe.throw(_(exc.message_for_user), frappe.PermissionError)
    except SalesAgentError as exc:
        frappe.throw(_(exc.message_for_user), frappe.ValidationError)


def _accounts(company: str) -> list[dict]:
    rows = frappe.get_all("Sales Social Account",
                          filters={"company": company, "enabled": 1, "platform": ["in", ["Facebook Page", "LinkedIn"]]},
                          fields=["name", "account_name", "platform"], order_by="account_name asc",
                          limit_page_length=100)
    return [{"account": r.name, "label": r.account_name, "channel": r.platform} for r in rows]


def _with_page_data(company: str, view: dict) -> dict:
    return {**view, "can_change": _is_manager(), "accounts": _accounts(company)}


@frappe.whitelist(methods=["GET"])
def get_autopilot() -> dict:
    _require_user()
    company = _company()
    return _with_page_data(company, default_autopilot_service().view(company))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def save_autopilot(settings: str | dict) -> dict:
    """Save what a manager chose. Unknown keys are ignored; there is no way to name a Company or an approver."""
    _require_manager()
    company = _company()
    try:
        data = json.loads(settings) if isinstance(settings, str) else dict(settings)
        if not isinstance(data, dict) or not isinstance(data.get("topics") or [], list):
            raise ValueError("not settings")
    except (TypeError, ValueError):
        frappe.throw(_("Please check this form."), frappe.ValidationError)
    view = _call(default_autopilot_service().save, company, _user(), data)
    frappe.db.commit()
    return _with_page_data(company, view)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def stop_autopilot() -> dict:
    _require_manager()
    company = _company()
    view = _call(default_autopilot_service().stop, company, _user())
    frappe.db.commit()
    return _with_page_data(company, view)
