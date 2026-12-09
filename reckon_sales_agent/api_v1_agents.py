"""Agent runs API (contracts.md section 9): authenticate, resolve Company, validate, estimate, check budget, create, enqueue.

The Company is resolved on the server from the session (``tenant.current_company``); no endpoint accepts one from the
browser. Every record named in a task is checked against that Company again inside the worker. Errors are the typed
``SalesAgentError``s with plain-language messages; ``detail`` never reaches the client.
"""

from __future__ import annotations

import json

import frappe
from frappe import _

from reckon_sales_agent.contracts import PermissionDenied, SalesAgentError
from reckon_sales_agent.tenant import current_company


def _service():
    from reckon_sales_agent.runtime.ports import default_service

    return default_service()


def _tasks(value) -> list[dict]:
    if isinstance(value, str):
        value = json.loads(value or "[]")
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        frappe.throw(_("Tasks must be a list."), frappe.ValidationError)
    return value


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as exc:
        frappe.throw(_(exc.message_for_user), frappe.PermissionError)
    except SalesAgentError as exc:
        frappe.throw(_(exc.message_for_user), frappe.ValidationError)


@frappe.whitelist(methods=["POST"])
def create_execution(objective: str, tasks, campaign_id: str | None = None, budget_limit: float | None = None,
                     idempotency_key: str | None = None) -> dict:
    """Start a run. Returns {execution_id, status, estimated_cost, approval_required, trace_id}."""
    company = current_company()
    return _call(_service().create, company, frappe.session.user, objective, _tasks(tasks), campaign_id=campaign_id,
                 budget_limit=float(budget_limit) if budget_limit not in (None, "") else None,
                 idempotency_key=idempotency_key)


@frappe.whitelist()
def get_execution(execution_id: str) -> dict:
    return _call(_service().get, current_company(), frappe.session.user, execution_id)


@frappe.whitelist(methods=["POST"])
def resume_execution(execution_id: str, decision: str, fingerprint: str) -> dict:
    """Approve or reject a paused step. ``fingerprint`` is the one get_execution returned; a changed one is void."""
    if decision not in ("approve", "reject"):
        frappe.throw(_("Decision must be approve or reject."), frappe.ValidationError)
    return _call(_service().resume, current_company(), frappe.session.user, execution_id,
                 approve=decision == "approve", fingerprint=fingerprint)


@frappe.whitelist(methods=["POST"])
def cancel_execution(execution_id: str) -> dict:
    return _call(_service().cancel, current_company(), frappe.session.user, execution_id)
