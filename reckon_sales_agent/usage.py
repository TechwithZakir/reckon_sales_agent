"""Settings, SaaS entitlement, plan quotas and the audit trail.

Every billable or outbound operation calls :func:`assert_entitled` and
:func:`reserve` on the server; nothing here trusts client-supplied values.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import nowdate

from reckon_sales_agent.constants import (
    DEFAULT_LIMITS,
    MODULE_KEY,
    PLATFORM_SETTINGS,
    USAGE_AI,
    USAGE_LIMIT_FIELDS,
    USAGE_SUPPORT_AI,
)


class QuotaExceeded(frappe.ValidationError):
    pass


class NotEntitled(frappe.PermissionError):
    pass


def platform_settings():
    return frappe.get_cached_doc(PLATFORM_SETTINGS)


def get_settings(company: str):
    """The Company's Sales Agent Settings, created with safe defaults if missing."""
    if not frappe.db.exists("Sales Agent Settings", company):
        frappe.get_doc({"doctype": "Sales Agent Settings", "company": company}).insert(ignore_permissions=True)
    return frappe.get_doc("Sales Agent Settings", company)


def is_internal_company(company: str, internal_companies: str | None) -> bool:
    """The vendor's own companies, listed one per line in Platform Settings."""
    listed = {line.strip().casefold() for line in (internal_companies or "").splitlines() if line.strip()}
    return bool(company) and company.strip().casefold() in listed


def assert_entitled(company: str) -> None:
    """Fail closed unless the Company has an active Sales Agent subscription.

    The vendor's own companies (Platform Settings > Internal Companies) need no
    subscription. This is decided by Company, never by user, because scheduled
    jobs run as Administrator for every tenant.
    """
    if not is_internal_company(company, platform_settings().get("internal_companies")):
        try:
            from reckon_saas_platform.saas import is_subscription_active
        except ImportError:
            frappe.throw(_("Reckon SaaS Platform is required for the Sales Agent."), NotEntitled)
        try:
            active = is_subscription_active(company, saas_module=MODULE_KEY)
        except Exception:
            frappe.log_error(title="Sales Agent entitlement check failed")
            active = False
        if not active:
            frappe.throw(
                _("{0} has no active Sales Agent subscription. Vendors can list their own companies under "
                  "Sales Agent Platform Settings > Internal Companies.").format(company),
                NotEntitled,
            )
    if not get_settings(company).enabled:
        frappe.throw(_("The Sales Agent is disabled for {0}.").format(company), NotEntitled)


def current_period() -> str:
    return nowdate()[:7]


def get_limit(company: str, usage_type: str) -> int:
    field = USAGE_LIMIT_FIELDS[usage_type]
    value = get_settings(company).get(field)
    if not value:
        value = platform_settings().get(field) or DEFAULT_LIMITS[field]
    return int(value)


def get_used(company: str, usage_type: str, period: str | None = None) -> int:
    # Query builder aggregate: Frappe 16 rejects SQL functions written as strings in ``fields``.
    from frappe.query_builder.functions import Sum

    ledger = frappe.qb.DocType("Sales Usage Ledger")
    total = (
        frappe.qb.from_(ledger)
        .select(Sum(ledger.quantity))
        .where(
            (ledger.company == company)
            & (ledger.usage_type == usage_type)
            & (ledger.period == (period or current_period()))
        )
    ).run()
    return int((total[0][0] if total else 0) or 0)


def remaining(company: str, usage_type: str) -> int:
    return max(get_limit(company, usage_type) - get_used(company, usage_type), 0)


def reserve(company: str, usage_type: str, quantity: int = 1, reference=None) -> None:
    """Record usage, refusing it when it would exceed the monthly plan limit."""
    if quantity <= 0:
        return
    if get_used(company, usage_type) + quantity > get_limit(company, usage_type):
        frappe.throw(
            _("Monthly {0} limit reached for {1}.").format(_(usage_type), company), QuotaExceeded
        )
    row = frappe.get_doc(
        {
            "doctype": "Sales Usage Ledger",
            "company": company,
            "usage_type": usage_type,
            "period": current_period(),
            "quantity": quantity,
            "reference_doctype": reference.doctype if reference else None,
            "reference_name": reference.name if reference else None,
        }
    ).insert(ignore_permissions=True)
    _remember_ai_reserve(usage_type, row.name)


_LAST_AI_RESERVE = "rsa_last_ai_reserve"


_LAST_SUPPORT_RESERVE = "rsa_last_support_reserve"


def _remember_ai_reserve(usage_type: str, ledger_row: str) -> None:
    """Remember the newest AI Call row of this request, so a call the provider refuses can be taken back.

    The Support AI Call row is remembered apart, so what a support answer (or a test in the test console) really used
    lands on its own row and never on an AI Call row."""
    if usage_type == USAGE_AI:
        setattr(frappe.local, _LAST_AI_RESERVE, ledger_row)
    elif usage_type == USAGE_SUPPORT_AI:
        setattr(frappe.local, _LAST_SUPPORT_RESERVE, ledger_row)


def record_ai_usage(record) -> None:
    """Put what an AI call really used (model, tokens, cost) on the AI Call ledger row the caller reserved for it.

    Same ledger, more detail: the row already counts the call against the monthly plan; now it also says which model
    ran, how many tokens went in and out and what it cost. Several calls under one reservation add up. A call with
    no reserved row (the reservation was taken back, or none was made) changes nothing. Never raises.
    """
    try:
        support = (record.feature or "") == "support_answer"
        row = getattr(frappe.local, _LAST_SUPPORT_RESERVE if support else _LAST_AI_RESERVE, None)
        if not row:
            return
        owner = frappe.db.get_value("Sales Usage Ledger", row, ["company", "usage_type"], as_dict=True)
        if not owner or owner.usage_type != (USAGE_SUPPORT_AI if support else USAGE_AI) \
                or (record.company and owner.company != record.company):
            return
        frappe.db.sql(
            "update `tabSales Usage Ledger` set model = %s, feature = %s, input_tokens = coalesce(input_tokens, 0) + %s, "
            "output_tokens = coalesce(output_tokens, 0) + %s, cache_tokens = coalesce(cache_tokens, 0) + %s, "
            "cost_usd = coalesce(cost_usd, 0) + %s where name = %s",
            (record.model[:140], record.feature[:140], int(record.input_tokens), int(record.output_tokens),
             int(record.cache_read_tokens + record.cache_write_tokens), float(record.cost_usd or 0), row))
    except Exception:  # noqa: BLE001 - accounting detail never fails the work
        pass


def refund_rejected_ai_call() -> bool:
    """Remove the AI Call row reserved for a call the AI account rejected (bad key, no credit).

    A refused call did no work and cost nothing, so it must not use up the Company's monthly AI calls. Returns True
    when a row was removed. Committed at once: the caller usually raises next, which would roll the removal back.
    """
    row = getattr(frappe.local, _LAST_AI_RESERVE, None)
    if not row:
        return False
    setattr(frappe.local, _LAST_AI_RESERVE, None)
    frappe.db.delete("Sales Usage Ledger", {"name": row, "usage_type": USAGE_AI})
    frappe.db.commit()
    return True


def grantable(requested: int, available: int) -> int:
    """How much of a request can be reserved now (pure): never more than asked, never below zero."""
    return max(min(int(requested or 0), int(available or 0)), 0)


def reserve_up_to(company: str, usage_type: str, quantity: int, reference=None) -> tuple[str | None, int]:
    """Reserve as much of ``quantity`` as the monthly limit still allows, before the paid call is made.

    Returns ``(ledger_row, granted)``; ``(None, 0)`` when nothing is left. Pair it with :func:`release` once the real
    use is known, so a Company at its limit never causes provider spend and unused quota is given back.
    """
    granted = grantable(quantity, remaining(company, usage_type))
    if granted <= 0:
        return None, 0
    row = frappe.get_doc(
        {
            "doctype": "Sales Usage Ledger",
            "company": company,
            "usage_type": usage_type,
            "period": current_period(),
            "quantity": granted,
            "reference_doctype": reference.doctype if reference else None,
            "reference_name": reference.name if reference else None,
        }
    ).insert(ignore_permissions=True)
    _remember_ai_reserve(usage_type, row.name)
    return row.name, granted


def release(ledger_row: str | None, granted: int, used: int) -> int:
    """Give back the unused part of a reservation; returns how much was released.

    The row keeps the quantity actually used and is removed when nothing was used.
    """
    unused = max(int(granted or 0) - max(int(used or 0), 0), 0)
    if not ledger_row or not unused:
        return 0
    keep = int(granted) - unused
    if keep > 0:
        frappe.db.set_value("Sales Usage Ledger", ledger_row, "quantity", keep, update_modified=False)
    else:
        frappe.db.delete("Sales Usage Ledger", {"name": ledger_row})
    return unused


def usage_summary(company: str) -> dict:
    return {
        usage_type: {"used": get_used(company, usage_type), "limit": get_limit(company, usage_type)}
        for usage_type in USAGE_LIMIT_FIELDS
    }


def log_activity(company: str, action: str, reference=None, summary: str = "", actor_type: str = "user",
                 agent: str | None = None, policy_outcome: str | None = None) -> None:
    """Append-only audit record. Never pass secrets or full contact values."""
    from reckon_sales_agent.agents.policy import agent_for

    frappe.get_doc(
        {
            "doctype": "Sales Agent Activity",
            "company": company,
            "action": action,
            "agent": agent or agent_for(action),
            "policy_outcome": policy_outcome,
            "actor_type": actor_type,
            "actor": frappe.session.user,
            "reference_doctype": reference.doctype if reference else None,
            "reference_name": reference.name if reference else None,
            "summary": (summary or "")[:1000],
            "correlation_id": getattr(frappe.local, "sales_agent_correlation_id", None),
        }
    ).insert(ignore_permissions=True)
