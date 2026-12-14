"""Agent runs API (contracts.md section 9): authenticate, resolve Company, validate, estimate, check budget, create, enqueue.

The Company is resolved on the server from the session (``tenant.current_company``); no endpoint accepts one from the
browser. Every record named in a task is checked against that Company again inside the worker. Errors are the typed
``SalesAgentError``s with plain-language messages; ``detail`` never reaches the client.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.contracts import PermissionDenied, SalesAgentError
from reckon_sales_agent.tenant import current_company


def _service():
    from reckon_sales_agent.runtime.ports import default_service

    return default_service()


def _require_user() -> None:
    """A signed-in user is needed before anything else; the service then checks the role in the Company."""
    if frappe.session.user == "Guest":
        frappe.throw(_("Sign in to use the agents."), frappe.PermissionError)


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
    _require_user()
    company = current_company()
    return _call(_service().create, company, frappe.session.user, objective, _tasks(tasks), campaign_id=campaign_id,
                 budget_limit=float(budget_limit) if budget_limit not in (None, "") else None,
                 idempotency_key=idempotency_key)


@frappe.whitelist()
def get_execution(execution_id: str) -> dict:
    _require_user()
    return _call(_service().get, current_company(), frappe.session.user, execution_id)


@frappe.whitelist(methods=["POST"])
def resume_execution(execution_id: str, decision: str, fingerprint: str) -> dict:
    """Approve or reject a paused step. ``fingerprint`` is the one get_execution returned; a changed one is void."""
    _require_user()
    if decision not in ("approve", "reject"):
        frappe.throw(_("Decision must be approve or reject."), frappe.ValidationError)
    return _call(_service().resume, current_company(), frappe.session.user, execution_id,
                 approve=decision == "approve", fingerprint=fingerprint)


@frappe.whitelist(methods=["POST"])
def cancel_execution(execution_id: str) -> dict:
    _require_user()
    return _call(_service().cancel, current_company(), frappe.session.user, execution_id)


@frappe.whitelist(methods=["GET"])
def list_executions(status: str | None = None, limit: int = 50, start: int = 0) -> dict:
    """The Company's runs, newest first: ``{items, count, start}``. GET."""
    _require_user()
    return _call(_service().list, current_company(), frappe.session.user, status or None, int(limit or 50),
                 int(start or 0))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def retry_execution(execution_id: str) -> dict:
    """Start a new run for the steps a failed or timed-out run did not finish."""
    _require_user()
    return _call(_service().retry, current_company(), frappe.session.user, execution_id)


def _spec(value) -> dict:
    if isinstance(value, str):
        value = json.loads(value or "{}")
    if not isinstance(value, dict):
        frappe.throw(_("The objective must be a set of details."), frappe.ValidationError)
    return value


@frappe.whitelist(methods=["GET"])
def get_plan_preview(spec) -> dict:
    """What the Supervisor would run for a campaign objective: ordered steps, which ones wait for a person, the cost."""
    _require_user()
    return _call(_service().preview, current_company(), frappe.session.user, _spec(spec))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def create_campaign_execution(spec, budget_limit: float | None = None, idempotency_key: str | None = None) -> dict:
    """Plan from a plain objective and start the run. Returns what ``create_execution`` returns."""
    _require_user()
    return _call(_service().create_from_objective, current_company(), frappe.session.user, _spec(spec),
                 budget_limit=float(budget_limit) if budget_limit not in (None, "") else None,
                 idempotency_key=idempotency_key)


@frappe.whitelist(methods=["GET"])
def get_run_metrics(days: int = 7) -> dict:
    """Counts and durations of this Company's runs (``observability.metrics_snapshot``). Needs permission to view runs."""
    _require_user()
    from reckon_sales_agent.runtime.observability import metrics_snapshot

    company = current_company()
    _call(_service().list, company, frappe.session.user, None, 1, 0)  # same view permission as the list
    return metrics_snapshot(company, max(1, min(int(days or 7), 90)))

