"""SLA clocks: pure deadlines and state, plus the cron that marks At risk and Breached once. Owner: CA1. Clean-room.

Written from design 5.5 only (SLA is an enterprise feature upstream; nothing was read or copied). Rules:

* The first-response clock starts at the first customer message, the resolution clock when the conversation opens.
* ``only_business_hours`` counts business minutes (``hours.add_minutes``); otherwise wall minutes.
* Each target is Ok when met in time, Breached when missed (late answer or the due time passed while waiting),
  At risk once ``at_risk_percent`` of the allowed time has passed, otherwise Ok. The state is the worst target.
* The clocks pause while a conversation is Snoozed or Pending; ``shift_deadlines`` moves the due times on resume.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from reckon_sales_agent.conversations import hours as hours_mod
from reckon_sales_agent.conversations.types import Deadlines, HoursSpec, SlaSpec, SlaState

UTC = timezone.utc
PAUSED_STATUSES = ("Snoozed", "Pending")
_RANK = {"None": 0, "Ok": 1, "At risk": 2, "Breached": 3}


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def compute_deadlines(policy: SlaSpec, start: datetime, hours: HoursSpec | None) -> Deadlines:
    use_hours = hours if policy.only_business_hours else None

    def due(minutes: int | None) -> datetime | None:
        return hours_mod.add_minutes(use_hours, start, int(minutes)) if minutes and minutes > 0 else None

    return Deadlines(first_response_due=due(policy.first_response_minutes), resolution_due=due(policy.resolution_minutes))


def _target_state(due: datetime | None, start: datetime | None, now: datetime, done_at: datetime | None,
                  at_risk_percent: int) -> SlaState:
    if due is None:
        return "None"
    due, now = _aware(due), _aware(now)
    if done_at is not None:
        return "Ok" if _aware(done_at) <= due else "Breached"
    if now > due:
        return "Breached"
    if start is not None:
        total = (due - _aware(start)).total_seconds()
        if total > 0 and (now - _aware(start)).total_seconds() / total * 100 >= max(1, min(int(at_risk_percent), 100)):
            return "At risk"
    return "Ok"


def sla_state(deadlines: Deadlines, now: datetime, first_reply_at: datetime | None, resolved_at: datetime | None,
              at_risk_percent: int = 80, start: datetime | None = None) -> SlaState:
    states = (
        _target_state(deadlines.first_response_due, start, now, first_reply_at, at_risk_percent),
        _target_state(deadlines.resolution_due, start, now, resolved_at, at_risk_percent),
    )
    return max(states, key=lambda s: _RANK[s])


def shift_deadlines(deadlines: Deadlines, paused_for: timedelta) -> Deadlines:
    """Move both due times later by the time the conversation was paused."""
    paused_for = max(paused_for, timedelta(0))
    return Deadlines(
        first_response_due=deadlines.first_response_due + paused_for if deadlines.first_response_due else None,
        resolution_due=deadlines.resolution_due + paused_for if deadlines.resolution_due else None)


def policy_applies(applies_to_priority: str | None, priority: str | None) -> bool:
    return not applies_to_priority or applies_to_priority == (priority or "None")


def spec_of(policy: dict) -> SlaSpec:
    return SlaSpec(first_response_minutes=int(policy.get("first_response_minutes") or 0) or None,
                   resolution_minutes=int(policy.get("resolution_minutes") or 0) or None,
                   only_business_hours=bool(policy.get("only_business_hours")),
                   at_risk_percent=int(policy.get("at_risk_percent") or 80))


# --------------------------------------------------------------------------- Frappe side


def start_clocks(company: str, conversation: str, start: datetime) -> str:
    """Pick the inbox's policy and store the due times on the conversation; returns the new state."""
    import frappe

    conv = frappe.db.get_value("Sales Conversation", {"name": conversation, "company": company},
                               ["inbox", "priority", "sla_policy"], as_dict=True)
    if not conv:
        return "None"
    policy_name = conv.sla_policy or (frappe.db.get_value("Conv Inbox", conv.inbox, "sla_policy") if conv.inbox else None)
    policy = frappe.db.get_value("Conv SLA Policy", {"name": policy_name, "company": company},
                                 ["first_response_minutes", "resolution_minutes", "only_business_hours",
                                  "applies_to_priority", "at_risk_percent"], as_dict=True) if policy_name else None
    if not policy or not policy_applies(policy.applies_to_priority, conv.priority):
        return "None"
    hours_name = frappe.db.get_value("Conv Inbox", conv.inbox, "business_hours") if conv.inbox else None
    deadlines = compute_deadlines(spec_of(policy), start, hours_mod.load_spec(company, hours_name))
    frappe.db.set_value("Sales Conversation", conversation, {
        "sla_policy": policy_name, "sla_first_response_due": _naive(deadlines.first_response_due),
        "sla_resolution_due": _naive(deadlines.resolution_due), "sla_state": "Ok"})
    return "Ok"


def _naive(value: datetime | None):
    """Frappe stores site-time datetimes without a zone (the same convention as the rest of the app)."""
    from reckon_sales_agent.conversations import service

    return service.to_site(value) if value else None


def check_sla(now: datetime | None = None) -> int:
    """Cron (every 5 minutes): mark At risk and Breached once each; returns how many conversations changed."""
    import frappe

    from reckon_sales_agent.conversations import service

    now = _aware(now) if now else service.utcnow()
    rows = frappe.get_all(
        "Sales Conversation",
        filters={"status": "Open", "sla_state": ["in", ["Ok", "At risk"]], "sla_first_response_due": ["is", "set"]},
        or_filters=None, fields=["name", "company", "sla_policy", "sla_state", "sla_first_response_due",
                                 "sla_resolution_due", "first_reply_at", "creation", "inbox"], limit=2000)
    rows += frappe.get_all(
        "Sales Conversation",
        filters={"status": "Open", "sla_state": ["in", ["Ok", "At risk"]], "sla_first_response_due": ["is", "not set"],
                 "sla_resolution_due": ["is", "set"]},
        fields=["name", "company", "sla_policy", "sla_state", "sla_first_response_due", "sla_resolution_due",
                "first_reply_at", "creation", "inbox"], limit=2000)
    changed = 0
    for row in rows:
        try:
            percent = int(frappe.db.get_value("Conv SLA Policy", row.sla_policy, "at_risk_percent") or 80) \
                if row.sla_policy else 80
            deadlines = Deadlines(_aware(service.as_utc(row.sla_first_response_due)) if row.sla_first_response_due else None,
                                  _aware(service.as_utc(row.sla_resolution_due)) if row.sla_resolution_due else None)
            state = sla_state(deadlines, now, service.as_utc(row.first_reply_at) if row.first_reply_at else None, None,
                              percent, service.as_utc(row.creation))
            if state == row.sla_state or state == "None":
                continue
            frappe.db.set_value("Sales Conversation", row.name, "sla_state", state)
            service.audit(row.company, row.name, f"sla_{'breached' if state == 'Breached' else 'at_risk'}",
                          actor=None, actor_type="System", detail={"state": state})
            _after_state_change(row, state)
            changed += 1
        except Exception:  # one bad row must not stop the others; the message carries ids only
            frappe.log_error(title="Conversation SLA check failed", message=f"conversation {row.name}")
    return changed


def _after_state_change(row, state: str) -> None:
    import frappe

    from reckon_sales_agent.conversations import notify, realtime, rules, service
    from reckon_sales_agent.conversations.types import ConvEvent

    owner = frappe.db.get_value("Sales Conversation", row.name, "assigned_to")
    if owner:
        notify.notify(row.company, owner, "sla_risk", row.name,
                      "A conversation is close to its reply deadline" if state == "At risk"
                      else "A conversation missed its reply deadline")
    realtime.publish(row.company, ConvEvent("conversation_updated", row.name, row.inbox or "", service.utcnow()))
    if state == "Breached":
        rules.run(row.company, "SLA breached", row.name)


# --------------------------------------------------------------------------- the Company's SLA policies (settings)


def list_policies(company: str) -> list[dict]:
    from reckon_sales_agent.conversations import service

    return service.config_list(company, "Conv SLA Policy", ["name", "title", "first_response_minutes", "resolution_minutes",
                                                            "only_business_hours", "applies_to_priority", "at_risk_percent"],
                               order_by="title asc")


def save_policy(company: str, actor: str, data: dict, name: str | None = None) -> str:
    from reckon_sales_agent.contracts.errors import ValidationFailed
    from reckon_sales_agent.conversations import service

    title = " ".join(str(data.get("title") or "").split())
    if not title or len(title) > 60:
        raise ValidationFailed("Give the policy a name (up to 60 characters).")
    try:
        first, resolution = int(data.get("first_response_minutes") or 0), int(data.get("resolution_minutes") or 0)
        percent = int(data.get("at_risk_percent") or 80)
    except (TypeError, ValueError):
        raise ValidationFailed("Enter whole numbers of minutes.") from None
    if not first and not resolution:
        raise ValidationFailed("Set a first reply time, a resolution time, or both.")
    if not 0 <= first <= 525600 or not 0 <= resolution <= 525600 or not 1 <= percent <= 99:
        raise ValidationFailed("Minutes must be between 0 and 525600, and 'at risk' between 1 and 99 percent.")
    if first and resolution and resolution < first:
        raise ValidationFailed("The time to finish cannot be shorter than the time to answer.")
    priority = data.get("applies_to_priority") or ""
    if priority not in ("", "Low", "Medium", "High", "Urgent"):
        raise ValidationFailed("Choose a priority from the list.")
    values = {"title": title, "first_response_minutes": first, "resolution_minutes": resolution,
              "only_business_hours": 1 if data.get("only_business_hours") else 0, "applies_to_priority": priority,
              "at_risk_percent": percent}
    return service.config_save(company, actor, "Conv SLA Policy", values, tuple(values), name)


def delete_policy(company: str, actor: str, name: str) -> None:
    from reckon_sales_agent.conversations import service

    service.config_delete(company, actor, "Conv SLA Policy", name)
