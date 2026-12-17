"""Desk services for the assistant's customer-record lookups (data skills): list, switch on or off, allowed details, test.

Owner: data-skills lane. Same rules as ``admin.py``: every function takes the Company first (the API resolves it on the server,
no function takes one from the browser), checks the person's right, and works through the Frappe ORM only.

* Reading needs ``reply`` (any agent), changing needs ``manage_assistant``.
* Letting a lookup's answers go out without approval needs ``enable_auto_reply`` (Company admins only), a typed
  confirmation, and is audited by the DocType controller.
* The lookups come from the registry, never from the browser: an unknown name, a detail the lookup does not offer, or a
  detail whose name looks like a secret is refused. The Company can only narrow what a lookup shows.
* The test box never changes a record and never sends anything. Without a conversation it only shows which lookup the question
  would use; with a conversation of this Company that the person may see, it runs the real lookup read-only for that
  conversation's own verified contact. It is audited as ``data_skill_test`` (ids and codes, never values) and does not use up
  the customer's daily allowance.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations.assistant import data_guard as guard
from reckon_sales_agent.conversations.assistant import data_registry as registry
from reckon_sales_agent.conversations.assistant import data_skills
from reckon_sales_agent.conversations.i18n import Msg

CONFIRM_PHRASE = "SEND WITHOUT APPROVAL"
TEST_EVENT = "data_skill_test"
MAX_QUESTION = 500
MAX_DAILY_CAP = 100000

# Fixed sentences of the test box (the Desk screen translates them, so they never carry a value).
MSG_GENERAL = ("This is a general question, so the assistant answers it from your sources, not from a customer's records. "
               "Ask about the customer's own things, for example: where is my order?")
MSG_NONE = "None of the lookups fits this question, so the assistant would answer from your sources or hand over to a person."
MSG_NO_LOOKUP = ("No lookup fits this question, or the lookups are switched off. "
                 "The assistant would answer from your sources or hand over to a person.")
MSG_WHICH = "This question would use the lookup shown above."
MSG_OFF = "It is switched off, so the assistant would hand over to a person."
MSG_VERIFIED_ONLY = "It runs only for a customer whose identity is verified. Choose a conversation to see what it would find."
MSG_FOUND_WAIT = ("Found records for this customer. Because they hold money or order details, "
                  "the answer would wait for a person to approve it.")
MSG_FOUND_SEND = "Found records for this customer. The answer may be sent by itself if the inbox is set to reply by itself."

# Plain sentences for the test box, keyed by the denial / failure code of the guard.
WHY = {
    guard.UNVERIFIED: "This customer has not been verified, so their records are not looked up.",
    guard.NO_CONTACT: "This conversation has no customer contact to look up.",
    guard.OPTED_OUT: "This customer asked not to be contacted, so their records are not looked up.",
    guard.AMBIGUOUS: "This phone number matches more than one customer, so a person has to check.",
    guard.NOT_ENABLED: "That lookup is switched off for your company.",
    guard.BAD_SKILL: "That lookup is switched off for your company.",
    guard.BAD_ARGS: "The assistant asked for something the lookup does not allow.",
    guard.CAP_CONVERSATION: "The limit of lookups for one conversation is used up for today.",
    guard.CAP_DAILY: "The daily limit of this lookup is used up.",
    "quota_exhausted": "Your AI answer limit is used up for now.",
    "data_pick_failed": "The assistant could not decide which lookup to use.",
    "no_rows": "No records were found for this customer.",
}


@dataclass
class Stored:
    """One Company's saved switch for one lookup (what ``Conv Data Skill`` holds)."""
    enabled: bool = False
    auto_send: bool = False
    max_rows: int = 0
    daily_cap: int = guard.DEFAULT_DAILY_CAP
    allowed_fields: tuple[str, ...] = ()


class Store(Protocol):
    def load(self, company: str) -> dict[str, Stored]: ...

    def save(self, company: str, skill: str, values: Stored) -> None: ...

    def calls_today(self, company: str, skill: str) -> int: ...

    def recent(self, company: str, limit: int) -> list[dict]: ...


# --------------------------------------------------------------------------- reading


def _view(spec: registry.DataSkill, stored: Stored | None, calls: int) -> dict:
    s = stored or Stored()
    allowed = set(s.allowed_fields) if s.allowed_fields else set(spec.field_names())
    return {
        "skill": spec.name, "title": spec.title, "description": spec.description, "sensitive": spec.sensitive,
        "configured": stored is not None, "enabled": s.enabled, "auto_send": bool(s.enabled and s.auto_send),
        "max_rows": s.max_rows, "max_rows_limit": spec.max_rows, "daily_cap": s.daily_cap, "calls_today": calls,
        "all_fields_allowed": not s.allowed_fields,
        "fields": [{"name": f.name, "label": f.label, "allowed": f.name in allowed,
                    "can_show": not guard.forbidden_field(f.name)} for f in spec.fields],
    }


def list_skills(company: str, ctx, store: Store | None = None) -> dict:
    """Every lookup the registry offers with this Company's switch, details and today's use."""
    from reckon_sales_agent.conversations import permissions

    permissions.assert_can(ctx, "reply")
    store = store or FrappeStore()
    saved = store.load(company)
    items = [_view(spec, saved.get(name), store.calls_today(company, name) if name in saved else 0)
             for name, spec in registry.SKILLS.items()]
    return {"items": items, "confirm_phrase": CONFIRM_PHRASE,
            "can_allow_auto_send": permissions.can(ctx, "enable_auto_reply")}


RECENT_LIMIT = 30
OUTCOME_WORDS = {"ok": "Found records", "empty": "Nothing found", "denied": "Not allowed", "failed": "Could not be done"}


def _lookup_row(row: dict) -> dict:
    """One audit row as a plain line. Only the skill, a code, a count and a conversation id are ever shown: the audit holds no values."""
    import json

    try:
        detail = json.loads(row.get("detail_json") or "{}")
    except ValueError:
        detail = {}
    detail = detail if isinstance(detail, dict) else {}
    event = str(row.get("event") or "")
    is_test = event == TEST_EVENT
    skill = "" if is_test else event[len(data_skills.AUDIT_EVENT):]
    spec = registry.SKILLS.get(skill or str(detail.get("skill") or ""))
    outcome = str(detail.get("outcome") or "")
    reason = str(detail.get("reason") or "")
    try:
        rows = max(0, int(detail.get("rows") or 0))
    except (TypeError, ValueError):
        rows = 0
    return {"when": str(row.get("creation") or "")[:19], "skill": spec.name if spec else skill,
            "title": spec.title if spec else "A lookup", "test": is_test, "conversation": row.get("conversation") or "",
            "outcome": OUTCOME_WORDS.get(outcome, "Could not be done"), "ok": outcome == "ok", "rows": rows,
            "why": WHY.get(reason, "") if outcome != "ok" else ""}


def recent_lookups(company: str, ctx, limit: int = RECENT_LIMIT, store: Store | None = None) -> dict:
    """The last lookups of this Company (real ones and test-box runs), newest first, for the Desk audit view."""
    from reckon_sales_agent.conversations import permissions

    permissions.assert_can(ctx, "reply")
    try:
        n = max(1, min(int(limit), 100))
    except (TypeError, ValueError):
        n = RECENT_LIMIT
    rows = (store or FrappeStore()).recent(company, n)
    return {"items": [_lookup_row(r) for r in rows[:n]]}


# --------------------------------------------------------------------------- changing


def _flag(value: Any) -> bool:
    return str(value).lower() in ("1", "true", "yes")


def _int(value: Any, low: int, high: int, what: str) -> int:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        raise ValidationFailed(Msg("Please enter a number for {0}.", what)) from None
    if not low <= number <= high:
        raise ValidationFailed(Msg("Please enter a number from {0} to {1} for {2}.", low, high, what))
    return number


def clean_change(spec: registry.DataSkill, data: dict, current: Stored) -> Stored:
    """The new switch built from what the person sent, checked. Unknown keys are ignored; bad values are refused."""
    out = Stored(current.enabled, current.auto_send, current.max_rows, current.daily_cap, current.allowed_fields)
    if "enabled" in data:
        out.enabled = _flag(data["enabled"])
    if "auto_send" in data:
        out.auto_send = _flag(data["auto_send"])
    if "max_rows" in data:
        out.max_rows = _int(data["max_rows"], 0, spec.max_rows, "the most records to show")
    if "daily_cap" in data:
        out.daily_cap = _int(data["daily_cap"], 1, MAX_DAILY_CAP, "the lookups allowed per day")
    if "allowed_fields" in data:
        raw = data["allowed_fields"]
        if not isinstance(raw, (list, tuple)):
            raise ValidationFailed("Choose the details from the list.")
        offered = set(spec.field_names())
        picked: list[str] = []
        for item in raw:
            name = str(item or "").strip()
            if name not in offered or guard.forbidden_field(name):
                raise ValidationFailed("One of the details is not something this lookup can show.")
            if name not in picked:
                picked.append(name)
        if not picked and raw:
            raise ValidationFailed("Choose at least one detail.")
        # Every detail ticked means "no narrowing": store it as empty so a detail added later is not silently allowed or hidden.
        out.allowed_fields = () if len(picked) == len(offered) else tuple(f for f in spec.field_names() if f in picked)
    if not out.enabled:
        out.auto_send = False
    return out


def save_skill(company: str, ctx, skill: str, data: dict, confirm: str | None = None, store: Store | None = None) -> dict:
    """Switch one lookup on or off, set its details and limits. The Company is the signed-in person's own."""
    from reckon_sales_agent.conversations import permissions

    permissions.assert_can(ctx, "manage_assistant")
    spec = registry.get(skill)
    if spec is None:
        raise ValidationFailed("Choose one of the lookups in the list.")
    store = store or FrappeStore()
    current = store.load(company).get(spec.name) or Stored()
    new = clean_change(spec, data if isinstance(data, dict) else {}, current)
    if new.auto_send and not current.auto_send:
        # Answers with money or order details leave without a person reading them first: admins only, typed confirmation.
        permissions.assert_can(ctx, "enable_auto_reply")
        if " ".join(str(confirm or "").upper().split()) != CONFIRM_PHRASE:
            raise ValidationFailed(Msg("To send answers without approval, type {0} to confirm.", CONFIRM_PHRASE))
    store.save(company, spec.name, new)
    return _view(spec, new, store.calls_today(company, spec.name))


# --------------------------------------------------------------------------- the conversation side panel

PANEL_EVENT = "data_skill_panel"
PANEL_LIMIT = 10
MSG_PANEL_OK = "The customer's recent orders and delivery status."
MSG_PANEL_EMPTY = "This customer has no orders yet."
MSG_PANEL_NO_CUSTOMER = "This contact does not match a customer with orders, so there is nothing to show. A person can check."
MSG_PANEL_UNVERIFIED = "This contact is not verified (for example a website visitor), so their orders are not shown."


def contact_orders(company: str, ctx, conversation: str, backend=None) -> dict:
    """Recent orders and delivery status of the conversation's verified contact, for the side panel next to the chat.

    The same identity rule and the same forced Company and customer filters as the assistant's ``my_orders`` lookup, the same
    detail allowlist (no address, no cost, no notes), read only. The person must be allowed to see the conversation. Switching
    the assistant's lookup on or off does not matter here: a person reads it, nothing is sent to the customer."""
    import dataclasses

    from reckon_sales_agent.conversations import permissions

    permissions.assert_can(ctx, "reply", str(conversation)[:140])
    spec = registry.get("my_orders")
    if spec is None:
        return {"status": "none", "message": MSG_PANEL_NO_CUSTOMER, "orders": []}
    backend = backend or data_skills.FrappeDataBackend(company, str(conversation)[:140])
    identity = backend.identity()
    if identity.blocked or not identity.verified or not identity.prospect:
        why = identity.blocked or (guard.UNVERIFIED if identity.prospect else guard.NO_CONTACT)
        _panel_audit(backend, "denied", why, 0)
        return {"status": "denied", "reason": why, "orders": [],
                "message": WHY.get(why, MSG_PANEL_UNVERIFIED) if identity.blocked else MSG_PANEL_UNVERIFIED}
    config = guard.SkillConfig(spec.name, True)
    try:
        query = guard.build_query(spec, config, identity, guard.parse_args(spec, {"status": "any"}), backend.now_iso())
    except guard.Denied as denied:
        _panel_audit(backend, "denied", denied.code, 0)
        return {"status": "denied", "reason": denied.code, "orders": [], "message": MSG_PANEL_NO_CUSTOMER}
    rows = backend.fetch(dataclasses.replace(query, limit=PANEL_LIMIT))[:PANEL_LIMIT]
    orders = [{"order": str(r.get("name") or ""), "date": str(r.get("transaction_date") or ""), "status": str(r.get("status") or ""),
               "delivery": str(r.get("delivery_status") or ""), "delivered_percent": _percent(r.get("per_delivered")),
               "currency": str(r.get("currency") or ""), "total": _money(r.get("grand_total"))} for r in rows]
    _panel_audit(backend, "ok" if orders else "empty", "" if orders else "no_rows", len(orders))
    return {"status": "ok" if orders else "empty", "orders": orders, "message": MSG_PANEL_OK if orders else MSG_PANEL_EMPTY}


def _percent(value: Any) -> float:
    try:
        return round(max(0.0, min(100.0, float(value))), 1)
    except (TypeError, ValueError):
        return 0.0


def _money(value: Any) -> float:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return 0.0


def _panel_audit(backend, outcome: str, reason: str, rows: int) -> None:
    """One audit row per panel read: codes and counts only. A failed audit never changes what is shown."""
    try:
        from reckon_sales_agent.conversations import service

        service.audit(backend.company, backend.conversation, PANEL_EVENT, None, "User",
                      {"skill": "my_orders", "outcome": outcome, "reason": reason, "rows": rows})
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).warning("data skill panel audit row failed")


# --------------------------------------------------------------------------- the test box


class _TestBackend:
    """The real backend with the audit changed: one ``data_skill_test`` row by the person, and the customer's daily allowance
    is not used up. Everything else (identity, configs, forced filters, fetch) is the same code that answers customers."""

    def __init__(self, inner, ctx):
        self.inner, self.ctx = inner, ctx

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def audit(self, skill, outcome, reason, rows, arg_names):
        from reckon_sales_agent.conversations import service

        service.audit(self.inner.company, self.inner.conversation, TEST_EVENT, self.ctx.user, "User",
                      {"skill": skill, "outcome": outcome, "reason": reason, "rows": rows, "args": [str(a)[:30] for a in arg_names]})


def _clean_question(question: str) -> str:
    text = " ".join(str(question or "").split())[:MAX_QUESTION]
    if len(text) < 3:
        raise ValidationFailed("Type a question a customer might ask.")
    return text


def try_question(company: str, ctx, question: str, conversation: str | None = None, backend=None, runner=None,
                  store: Store | None = None) -> dict:
    """What the assistant would do with this question about the customer's own records. Nothing is sent or changed."""
    from reckon_sales_agent.conversations import permissions

    permissions.assert_can(ctx, "manage_assistant")
    text = _clean_question(question)
    if not guard.wants_own_records(text):
        return {"mode": "general", "uses_records": False, "message": MSG_GENERAL}
    if runner is None:
        from reckon_sales_agent.conversations.assistant.frappe_ports import FrappePorts

        runner = FrappePorts(company, "").runner()
    if conversation:
        permissions.assert_can(ctx, "view", str(conversation)[:140])
        backend = _TestBackend(backend or data_skills.FrappeDataBackend(company, str(conversation)[:140]), ctx)
        return _run_for_conversation(backend, runner, text, ctx, company)
    return _which_lookup(company, runner, text, store or FrappeStore())


def _which_lookup(company: str, runner, text: str, store: Store) -> dict:
    """Without a customer: which lookup the question would pick, and whether it is on. No records are read."""
    out = data_skills.DataOutcome()
    pick = data_skills.choose(runner, list(registry.SKILLS.values()), text, [], out)
    if pick is None:
        return {"mode": "which", "uses_records": True, "status": "failed", "message": WHY.get(out.reason, WHY["data_pick_failed"])}
    spec = registry.get(pick.skill)
    if spec is None:
        return {"mode": "which", "uses_records": True, "status": "none",
                "message": MSG_NONE}
    saved = store.load(company).get(spec.name)
    enabled = bool(saved and saved.enabled)
    shown = [f.label for f in spec.fields if (not saved or not saved.allowed_fields or f.name in saved.allowed_fields)
             and not guard.forbidden_field(f.name)]
    waits = spec.sensitive and not (saved and saved.auto_send)
    return {"mode": "which", "uses_records": True, "status": "picked", "skill": spec.name, "title": spec.title, "enabled": enabled,
            "details": shown, "needs_verified_customer": True,
            "decision": "waits_for_approval" if waits else "can_be_sent",
            "message": MSG_WHICH, "note": "" if enabled else MSG_OFF, "hint": MSG_VERIFIED_ONLY}


def _run_for_conversation(backend, runner, text: str, ctx, company: str) -> dict:
    outcome = data_skills.lookup(backend, runner, text, [], "en")
    spec = registry.get(outcome.skill) if outcome.skill else None
    base = {"mode": "conversation", "uses_records": True, "status": outcome.status, "skill": outcome.skill,
            "title": spec.title if spec else ""}
    if outcome.status == "ok" and outcome.passage:
        waits = outcome.sensitive and not outcome.auto_send
        return {**base, "records": outcome.passage.text, "decision": "waits_for_approval" if waits else "can_be_sent",
                "message": MSG_FOUND_WAIT if waits else MSG_FOUND_SEND}
    if outcome.status == "none":
        return {**base, "message": MSG_NO_LOOKUP}
    return {**base, "message": WHY.get(outcome.reason, "The assistant would hand this over to a person.")}


# --------------------------------------------------------------------------- Frappe store


class FrappeStore:
    """``Conv Data Skill`` rows through the ORM. Every read and write filters by the Company; a row of another Company is
    never touched even if its name is known."""

    def load(self, company: str) -> dict[str, Stored]:
        import frappe

        if not frappe.db.exists("DocType", "Conv Data Skill"):
            return {}
        out: dict[str, Stored] = {}
        for row in frappe.get_all("Conv Data Skill", filters={"company": company},
                                  fields=["name", "skill", "enabled", "auto_send", "max_rows", "daily_cap"], limit=100):
            fields = frappe.get_all("Conv Data Skill Field", filters={"parent": row["name"], "parenttype": "Conv Data Skill"},
                                    pluck="fieldname", order_by="idx asc", limit=60)
            out[row["skill"]] = Stored(bool(row["enabled"]), bool(row["auto_send"]), int(row["max_rows"] or 0),
                                       int(row["daily_cap"] or guard.DEFAULT_DAILY_CAP), tuple(fields))
        return out

    def save(self, company: str, skill: str, values: Stored) -> None:
        import frappe

        name = frappe.db.get_value("Conv Data Skill", {"company": company, "skill": skill}, "name")
        doc = frappe.get_doc("Conv Data Skill", name) if name else frappe.new_doc("Conv Data Skill")
        if not name:
            doc.company, doc.skill = company, skill
        doc.enabled, doc.auto_send = int(values.enabled), int(values.auto_send)
        doc.max_rows, doc.daily_cap = values.max_rows, values.daily_cap
        doc.set("allowed_fields", [])
        for f in values.allowed_fields:
            doc.append("allowed_fields", {"fieldname": f})
        doc.flags.ignore_permissions = True        # the caller has checked the person's right; the controller validates and audits
        doc.save() if name else doc.insert()

    def recent(self, company: str, limit: int) -> list[dict]:
        import frappe

        return frappe.get_all("Conv Audit Event", filters={"company": company, "event": ["like", "data_skill%"]},
                              fields=["creation", "event", "conversation", "detail_json"], order_by="creation desc", limit=limit)

    def calls_today(self, company: str, skill: str) -> int:
        import frappe
        from frappe.utils import today

        return frappe.db.count("Conv Audit Event", {"company": company, "event": data_skills.AUDIT_EVENT + skill,
                                                    "creation": [">=", today()]})
