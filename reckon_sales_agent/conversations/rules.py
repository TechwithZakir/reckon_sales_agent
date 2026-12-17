"""Conversation rules: pure matching and a closed action list; macros run the same actions. Owner: CA1.

Written from design 5.4 (our own condition list and operators). Safety:

* the action list is closed (``ACTIONS``); ``validate_action`` rejects anything else and any unknown parameter;
* a rule cannot start itself, and the chain depth is capped at ``MAX_DEPTH`` per event;
* every run is recorded as a Conv Audit Event (rule name and action names, never message text);
* a rule or macro message goes through ``agents.policy.decide`` before it can reach a customer.
"""

from __future__ import annotations

import json
import re
from contextvars import ContextVar

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.conversations.i18n import Msg
from reckon_sales_agent.conversations.types import RuleSpec

ACTIONS = ("assign_agent", "assign_team", "add_label", "remove_label", "set_priority", "snooze", "resolve",
           "send_template_message", "add_private_note", "notify_team", "send_webhook", "set_attribute", "mark_pending",
           "run_assistant")  # closed list, design 5.4
MAX_DEPTH = 5
EVENTS = ("Conversation created", "Conversation updated", "Message created", "Conversation reopened", "SLA breached",
          "Idle for N hours")
OPERATORS = ("equal_to", "not_equal_to", "contains", "does_not_contain", "is_present", "is_not_present", "greater_than",
             "less_than")
FIELDS = ("channel", "inbox", "status", "priority", "label", "assignee", "team", "message_text", "language",
          "business_hours", "first_message", "waiting_minutes")  # plus "attribute:<key>"
_PRIORITIES = ("None", "Low", "Medium", "High", "Urgent")
_ATTR = re.compile(r"^attribute:[a-z][a-z0-9_]{0,31}$")
# action -> {parameter: (kind, maximum length or range)}
_SCHEMA: dict[str, dict[str, tuple]] = {
    "assign_agent": {"user": ("str", 140)}, "assign_team": {"team": ("str", 140)},
    "add_label": {"label": ("str", 140)}, "remove_label": {"label": ("str", 140)},
    "set_priority": {"priority": ("choice", _PRIORITIES)}, "snooze": {"hours": ("int", (1, 720))},
    "resolve": {}, "mark_pending": {}, "run_assistant": {},
    "send_template_message": {"canned": ("str", 140)}, "add_private_note": {"text": ("str", 2000)},
    "notify_team": {"team": ("str", 140), "message": ("str", 140)}, "send_webhook": {"subscription": ("str", 140)},
    "set_attribute": {"key": ("key", 32), "value": ("str", 200)},
}
# What a person needs before a macro may run each action for them.
_NEEDS = {"assign_agent": "assign", "assign_team": "assign", "add_label": "label", "remove_label": "label",
          "set_priority": "set_priority", "snooze": "set_status", "resolve": "set_status", "mark_pending": "set_status",
          "send_template_message": "reply", "add_private_note": "note", "notify_team": "note",
          "send_webhook": "manage_config", "set_attribute": "note", "run_assistant": "reply"}
_DEPTH: ContextVar[int] = ContextVar("conv_rule_depth", default=0)
_RUNNING: ContextVar[frozenset] = ContextVar("conv_rules_running", default=frozenset())


# --------------------------------------------------------------------------- pure


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _condition(field: str, operator: str, value: str, facts: dict) -> bool:
    if field not in FIELDS and not _ATTR.match(field or "") or operator not in OPERATORS:
        return False  # unknown: fail closed (validation refuses to save such a rule)
    actual = facts.get(field) if field in FIELDS else (facts.get("attributes") or {}).get(field[10:])
    if field == "label":
        labels = {str(x).casefold() for x in (actual or [])}
        if operator in ("equal_to", "contains"):
            return _text(value).casefold() in labels
        if operator in ("not_equal_to", "does_not_contain"):
            return _text(value).casefold() not in labels
        return bool(labels) if operator == "is_present" else not labels
    if operator == "is_present":
        return actual not in (None, "", [], False)
    if operator == "is_not_present":
        return actual in (None, "", [], False)
    if field in ("first_message", "business_hours"):
        want = _text(value).casefold() in ("true", "1", "yes", "open")
        return bool(actual) == want if operator == "equal_to" else bool(actual) != want
    if operator in ("greater_than", "less_than"):
        a, b = _number(actual), _number(value)
        return a is not None and b is not None and (a > b if operator == "greater_than" else a < b)
    a, b = _text(actual).casefold(), _text(value).casefold()
    return {"equal_to": a == b, "not_equal_to": a != b, "contains": bool(b) and b in a,
            "does_not_contain": b not in a}[operator]


def matches(rule: RuleSpec, facts: dict) -> bool:
    """Do the rule's conditions hold for ``facts``? The event, if the facts name one, must also be the rule's."""
    event = facts.get("event")
    if event and rule.event and event != rule.event:
        return False
    if not rule.conditions:
        return True
    results = (_condition(f, o, v, facts) for f, o, v in rule.conditions)
    return all(results) if rule.match_mode != "Any" else any(results)


def validate_action(action: str, params: dict) -> dict:
    """The cleaned parameters of one action; raises ``ValidationFailed`` for an unknown action or a bad parameter."""
    if action not in ACTIONS:
        raise ValidationFailed("This action is not available.")
    params = dict(params or {})
    schema = _SCHEMA[action]
    extra = set(params) - set(schema)
    if extra:
        raise ValidationFailed("This action has a setting that is not allowed.")
    clean: dict = {}
    for name, (kind, limit) in schema.items():
        value = params.get(name)
        if value in (None, ""):
            raise ValidationFailed(Msg("Fill in '{0}' for this action.", name.replace('_', ' ')))
        if kind == "choice":
            if value not in limit:
                raise ValidationFailed("Choose one of the listed values.")
            clean[name] = value
        elif kind == "int":
            number = _number(value)
            if number is None or int(number) != number or not limit[0] <= int(number) <= limit[1]:
                raise ValidationFailed(Msg("Enter a whole number from {0} to {1}.", limit[0], limit[1]))
            clean[name] = int(number)
        elif kind == "key":
            if not re.match(r"^[a-z][a-z0-9_]{0,31}$", str(value)):
                raise ValidationFailed("Use a short key with lowercase letters, numbers and underscores.")
            clean[name] = str(value)
        else:
            text = " ".join(str(value).split())
            if not text or len(text) > limit:
                raise ValidationFailed(Msg("Keep '{0}' under {1} characters.", name.replace('_', ' '), limit))
            clean[name] = text
    return clean


def validate_conditions(match_mode: str, conditions: list[tuple[str, str, str]]) -> None:
    if match_mode not in ("All", "Any"):
        raise ValidationFailed("Choose whether all or any condition must match.")
    for field, operator, _value in conditions:
        if (field not in FIELDS and not _ATTR.match(field or "")) or operator not in OPERATORS:
            raise ValidationFailed("One of the conditions is not available.")


def current_depth() -> int:
    return _DEPTH.get()


# --------------------------------------------------------------------------- Frappe side


def _facts(company: str, conversation: str, message: str | None, event: str) -> dict:
    import frappe

    from reckon_sales_agent.conversations import hours as hours_mod
    from reckon_sales_agent.conversations import service

    row = frappe.db.get_value("Sales Conversation", {"name": conversation, "company": company},
                              ["inbox", "status", "priority", "assigned_to", "team", "waiting_since", "prospect",
                               "last_channel", "display_id", "creation"], as_dict=True)
    if not row:
        return {}
    inbox = frappe.db.get_value("Conv Inbox", row.inbox, ["channel_type", "business_hours"], as_dict=True) \
        if row.inbox else None
    labels = frappe.get_all("Conv Conversation Label", filters={"conversation": conversation, "company": company},
                            pluck="label", limit=100)
    titles = [frappe.db.get_value("Conv Label", x, "title") or x for x in labels]
    text, language = "", None
    if message:
        m = frappe.db.get_value("Sales Chat Message", {"name": message, "company": company},
                                ["body_text", "text", "content_language"], as_dict=True)
        if m:
            text, language = (m.body_text or m.text or ""), m.content_language
    spec = hours_mod.load_spec(company, inbox.business_hours) if inbox and inbox.business_hours else None
    waiting = 0
    if row.waiting_since:
        waiting = hours_mod.minutes_between(None, service.as_utc(row.waiting_since), service.utcnow())
    attributes = {}
    if row.prospect:
        try:
            attributes = json.loads(frappe.db.get_value("Conv Contact Profile", {"company": company,
                                                                                  "prospect": row.prospect},
                                                        "attributes_json") or "{}")
        except ValueError:
            attributes = {}
    return {"event": event, "channel": inbox.channel_type if inbox else None, "inbox": row.inbox, "status": row.status,
            "priority": row.priority or "None", "label": titles, "assignee": row.assigned_to, "team": row.team,
            "message_text": text, "language": language, "waiting_minutes": waiting, "attributes": attributes,
            "business_hours": hours_mod.is_open(spec, service.utcnow()) if spec else True,
            "first_message": event == "Conversation created"}


def run(company: str, event: str, conversation: str, message: str | None = None, depth: int = 0) -> list[str]:
    """Run the Company's enabled rules for ``event`` on one conversation; returns the names of the rules that ran."""
    import frappe

    from reckon_sales_agent.conversations import service

    depth = max(depth, _DEPTH.get())
    if depth >= MAX_DEPTH:
        service.audit(company, conversation, "rule_depth_stopped", None, "Rule", {"event": event})
        return []
    facts = _facts(company, conversation, message, event)
    if not facts:
        return []
    ran: list[str] = []
    rows = frappe.get_all("Conv Rule", filters={"company": company, "enabled": 1, "event": event},
                          fields=["name", "title", "match_mode", "inbox"], order_by="creation asc", limit=200)
    for row in rows:
        if row.name in _RUNNING.get() or (row.inbox and row.inbox != facts.get("inbox")):
            continue  # a rule never starts itself, and an inbox-bound rule stays in its inbox
        conditions = tuple((c.field, c.operator, c.value or "") for c in frappe.get_all(
            "Conv Condition", filters={"parent": row.name, "parenttype": "Conv Rule"}, fields=["field", "operator", "value"],
            order_by="idx asc", limit=50))
        spec = RuleSpec(event=event, match_mode=row.match_mode or "All", conditions=conditions)
        if not matches(spec, facts):
            continue
        actions = _load_actions(row.name, "Conv Rule")
        token_d, token_r = _DEPTH.set(depth + 1), _RUNNING.set(_RUNNING.get() | {row.name})
        try:
            for action, params in actions:
                try:
                    _execute(company, conversation, action, params, f"rule:{row.title}"[:140], actor_type="Rule")
                except Exception:  # one failing action must not stop the rest; ids only in the log
                    frappe.log_error(title="Conversation rule action failed", message=f"rule {row.name} action {action}")
        finally:
            _DEPTH.reset(token_d)
            _RUNNING.reset(token_r)
        frappe.db.set_value("Conv Rule", row.name, {"run_count": int(frappe.db.get_value("Conv Rule", row.name,
                                                                                         "run_count") or 0) + 1,
                                                    "last_run_at": service.to_site(service.utcnow())},
                            update_modified=False)
        service.audit(company, conversation, "rule_run", f"rule:{row.title}", "Rule",
                      {"rule": row.name, "actions": [a for a, _ in actions]})
        ran.append(row.name)
    return ran


def _load_actions(parent: str, parenttype: str) -> list[tuple[str, dict]]:
    import frappe

    out = []
    for row in frappe.get_all("Conv Action", filters={"parent": parent, "parenttype": parenttype},
                              fields=["action", "params_json"], order_by="idx asc", limit=30):
        try:
            params = json.loads(row.params_json or "{}")
            out.append((row.action, validate_action(row.action, params if isinstance(params, dict) else {})))
        except (ValueError, ValidationFailed):
            continue  # a stored action that no longer validates is skipped, never run
    return out


def run_macro(company: str, conversation: str, macro: str, actor: str) -> None:
    """Run one macro of the Company for ``actor`` (a person); each action needs the permission its name implies."""
    import frappe

    from reckon_sales_agent.conversations import permissions

    row = frappe.db.get_value("Conv Macro", {"name": macro, "company": company},
                              ["title", "visibility", "owner_user"], as_dict=True)
    if not row or (row.visibility == "Personal" and row.owner_user != actor):
        raise PermissionDenied("You cannot use this macro.")
    ctx = permissions.user_ctx(actor)
    facts = permissions.facts_for(company, conversation)
    if facts is None:
        raise PermissionDenied(permissions.DENIED)
    actions = _load_actions(macro, "Conv Macro")
    for action, _params in actions:  # check everything first: a macro never runs half-way for lack of permission
        if not permissions.can(ctx, _NEEDS[action], facts):
            raise PermissionDenied("This macro does something you are not allowed to do.")
    depth_token = _DEPTH.set(_DEPTH.get() + 1)
    try:
        for action, params in actions:
            _execute(company, conversation, action, params, actor, actor_type="User")
    finally:
        _DEPTH.reset(depth_token)
    from reckon_sales_agent.conversations import service

    service.audit(company, conversation, "macro_run", actor, "User", {"macro": macro, "actions": [a for a, _ in actions]})


def _execute(company: str, conversation: str, action: str, params: dict, actor: str, actor_type: str) -> None:
    from reckon_sales_agent.conversations import canned, messages, service

    if action == "assign_agent":
        service.assign_internal(company, conversation, actor, params["user"], None)
    elif action == "assign_team":
        service.assign_internal(company, conversation, actor, None, params["team"], keep_user=True)
    elif action == "add_label":
        service.add_label(company, conversation, _label_name(company, params["label"]), actor)
    elif action == "remove_label":
        service.remove_label(company, conversation, _label_name(company, params["label"]), actor)
    elif action == "set_priority":
        service.set_priority(company, conversation, params["priority"], actor)
    elif action == "snooze":
        from datetime import timedelta

        service.set_status(company, conversation, "Snoozed", actor, until=service.utcnow() + timedelta(hours=params["hours"]))
    elif action == "resolve":
        service.set_status(company, conversation, "Resolved", actor)
    elif action == "mark_pending":
        service.set_status(company, conversation, "Pending", actor)
    elif action == "add_private_note":
        messages.add_note(company, conversation, actor, params["text"])
    elif action == "send_template_message":
        messages.send_template(company, conversation, actor, params["canned"], canned)
    elif action == "notify_team":
        service.notify_team(company, conversation, params["team"], params["message"])
    elif action == "send_webhook":
        service.send_webhook(company, conversation, params["subscription"])
    elif action == "set_attribute":
        from reckon_sales_agent.conversations import attributes

        attributes.set_conversation_attribute(company, conversation, params["key"], params["value"])
    elif action == "run_assistant":
        service.request_assistant(company, conversation)


def _label_name(company: str, label: str) -> str:
    """A label given by name or by title -> the Conv Label of the Company."""
    import frappe

    name = frappe.db.get_value("Conv Label", {"company": company, "name": label}) or \
        frappe.db.get_value("Conv Label", {"company": company, "title": label})
    if not name:
        raise ValidationFailed("That label does not exist.")
    return name


# --------------------------------------------------------------------------- the Company's rules (settings)


def list_rules(company: str) -> list[dict]:
    import frappe

    from reckon_sales_agent.conversations import service

    out = service.config_list(company, "Conv Rule", ["name", "title", "enabled", "event", "match_mode", "inbox", "run_count",
                                                     "last_run_at"], order_by="creation asc")
    for row in out:
        row["conditions"] = [dict(c) for c in frappe.get_all("Conv Condition", filters={
            "parent": row["name"], "parenttype": "Conv Rule"}, fields=["field", "operator", "value"], order_by="idx asc")]
        row["actions"] = [{"action": a.action, "params": json.loads(a.params_json or "{}")} for a in frappe.get_all(
            "Conv Action", filters={"parent": row["name"], "parenttype": "Conv Rule"}, fields=["action", "params_json"],
            order_by="idx asc")]
    return out


def save_rule(company: str, actor: str, data: dict, name: str | None = None) -> str:
    from reckon_sales_agent.conversations import service

    title = " ".join(str(data.get("title") or "").split())
    if not title or len(title) > 80:
        raise ValidationFailed("Give the rule a name (up to 80 characters).")
    event = data.get("event")
    if event not in EVENTS:
        raise ValidationFailed("Choose when the rule runs.")
    conditions = [(str(c.get("field") or ""), str(c.get("operator") or ""), str(c.get("value") or ""))
                  for c in (data.get("conditions") or [])[:20]]
    validate_conditions(data.get("match_mode") or "All", conditions)
    raw_actions = data.get("actions") or []
    if not 1 <= len(raw_actions) <= 10:
        raise ValidationFailed("Add between 1 and 10 actions.")
    actions = []
    for item in raw_actions:
        params = validate_action(str(item.get("action") or ""), item.get("params") or {})
        actions.append({"action": item["action"], "params_json": json.dumps(params, sort_keys=True)})
    service.authorize(company, actor, "manage_config")
    if data.get("inbox"):
        service.own(company, "Conv Inbox", data["inbox"])
    values = {"title": title, "enabled": 1 if data.get("enabled", True) else 0, "event": event,
              "match_mode": data.get("match_mode") or "All", "inbox": data.get("inbox") or None}
    return service.config_save(company, actor, "Conv Rule", values, tuple(values), name, children={
        "conditions": [{"field": f, "operator": o, "value": v} for f, o, v in conditions], "actions": actions})


def delete_rule(company: str, actor: str, name: str) -> None:
    from reckon_sales_agent.conversations import service

    service.config_delete(company, actor, "Conv Rule", name)
