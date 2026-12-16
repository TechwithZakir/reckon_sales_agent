"""The guard around every data skill: identity, arguments, forced filters, field allowlist, caps, rendering. Pure. Owner: data-skills lane.

Nothing in this file reads the database or a model. The model's output is only ever a skill name plus arguments, and both
are checked here against the registry. The Company, the contact's key and every filter come from the server (``Identity``,
loaded by the port from the conversation), never from the model, the customer's text or the browser.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pydantic import BaseModel, ValidationError

from reckon_sales_agent.conversations.assistant.data_registry import SKILLS, DataSkill
from reckon_sales_agent.conversations.helpcenter.search import normalise

# A field whose name suggests a secret, an internal note, a cost or a margin can never be in an allowlist.
FORBIDDEN_FIELD = re.compile(r"(secret|token|password|passwd|api_?key|private|signature|otp|internal|note|remark|comment|"
                             r"cost|margin|profit|valuation|incoming_rate|buying|commission|discount_reason|owner|"
                             r"assigned|email_status|review|score)", re.I)
MAX_VALUE_CHARS = 120
MAX_CALLS_PER_CONVERSATION = 3
DEFAULT_DAILY_CAP = 200
VERIFIED_CHANNELS = frozenset({"WhatsApp", "Messenger", "Instagram", "Telegram", "Email", "SMS"})

# Reasons (codes, for the audit row and policy.REASONS).
UNVERIFIED, NOT_ENABLED, NO_CONTACT, BAD_SKILL, BAD_ARGS, CAP_CONVERSATION, CAP_DAILY = (
    "data_unverified", "data_not_enabled", "data_no_contact", "data_bad_skill", "data_bad_args", "data_cap_conversation",
    "data_cap_daily")


class Denied(Exception):
    """A lookup that must not run. ``code`` is a reason code; the message is never shown to the customer."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Identity:
    """Who the conversation's contact is, resolved by the server. ``verified`` is true only when the channel proves it."""
    company: str
    conversation: str
    prospect: str | None = None
    crm_lead: str | None = None
    erp_customer: str | None = None
    verified: bool = False
    phone: str | None = None            # the contact's phone as stored; only used through ``phone_key``
    blocked: str = ""                   # why no lookup may run although the channel proves who it is: OPTED_OUT or AMBIGUOUS

    def key_for(self, owner: str) -> str | None:
        if owner == "company":
            return self.company
        if owner == "prospect_phone":
            return phone_key(self.phone)
        return {"prospect": self.prospect, "crm_lead": self.crm_lead, "erp_customer": self.erp_customer}.get(owner)


OPTED_OUT, AMBIGUOUS = "opted_out", "ambiguous"


def customers_matching_phone(phone: str | None, candidates) -> set[str]:
    """The ERP customers whose stored phone has the same last 10 digits as ``phone``. ``candidates`` are (customer, stored
    phone) pairs read by the caller. A phone too short to identify anyone matches nothing."""
    key = phone_key(phone)
    return {str(name) for name, stored in candidates if key and phone_key(stored) == key}


def pick_customer(*groups) -> tuple[str | None, str]:
    """One ERP customer from every way the contact was matched (email, phone). Exactly one distinct customer is used; two
    different customers, from one way or from two ways that disagree, is ambiguous and nobody is chosen."""
    found = {str(n) for g in groups for n in (g or ()) if n}
    if len(found) == 1:
        return next(iter(found)), ""
    return None, AMBIGUOUS if found else ""


def phone_key(phone: str | None) -> str | None:
    """The last 10 digits of a phone number, or None when there are fewer than 7 digits (too short to identify anyone)."""
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    return digits[-10:] if len(digits) >= 7 else None


@dataclass(frozen=True)
class SkillConfig:
    """One Company's switch for one skill (``Conv Data Skill``). No row means off."""
    skill: str
    enabled: bool = False
    allowed_fields: tuple[str, ...] = ()         # empty = every field of the registry entry
    max_rows: int = 0                            # 0 = the registry's cap; never above it
    daily_cap: int = DEFAULT_DAILY_CAP
    auto_send: bool = False                      # the Company lets answers from this skill go out without approval (default: a draft)


@dataclass(frozen=True)
class Query:
    doctype: str
    filters: tuple[tuple[str, str, object], ...]
    fields: tuple[str, ...]
    order_by: str
    limit: int


def is_verified(channel: str | None, prospect_confirmed: bool, anonymous_visitor: bool) -> bool:
    """A contact is verified when the channel itself proves who they are (an account on a messaging platform, a mailbox they
    answered from) or they confirmed their details; an anonymous website visitor never is."""
    if anonymous_visitor:
        return bool(prospect_confirmed)
    return bool(prospect_confirmed) or (channel or "") in VERIFIED_CHANNELS


def forbidden_field(name: str) -> bool:
    return bool(FORBIDDEN_FIELD.search(name or ""))


def skill_problems(s: DataSkill) -> list[str]:
    """Static checks for one skill: no forbidden field, a cap, a Company field and (for a contact skill) a contact key."""
    out = [f"{s.name}.{f.name}" for f in s.fields if forbidden_field(f.name)]
    if not s.company_field or not (s.owner_field or s.owner == "company") or not 1 <= s.max_rows <= 20:
        out.append(f"{s.name}: caps")
    return out


def registry_problems() -> list[str]:
    """Static checks run by the tests: every skill, built in or from another app, passes ``skill_problems``."""
    return [p for s in SKILLS.values() for p in skill_problems(s)]


def effective_fields(spec: DataSkill, config: SkillConfig) -> tuple[str, ...]:
    """The registry allowlist, narrowed (never widened) by the Company's own choice."""
    registry = spec.field_names()
    if not config.allowed_fields:
        return registry
    return tuple(f for f in registry if f in set(config.allowed_fields))


def parse_args(spec: DataSkill, raw: object) -> BaseModel:
    """The model's arguments, validated. Unknown keys (a company, a user, a table, a filter) are refused, not ignored."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise Denied(BAD_ARGS)
    try:
        return spec.args_model.model_validate(raw)
    except ValidationError as exc:
        raise Denied(BAD_ARGS) from exc


def build_query(spec: DataSkill, config: SkillConfig, identity: Identity, args: BaseModel, now_iso: str) -> Query:
    """The one query a skill may run. The Company and the contact's key are always the first two filters (the Company alone
    for a ``company`` owner)."""
    if not identity.company:
        raise Denied(NO_CONTACT)
    if spec.owner != "company":
        if not identity.prospect:
            raise Denied(NO_CONTACT)
        if identity.blocked:
            raise Denied(identity.blocked)
        if not identity.verified:
            raise Denied(UNVERIFIED)
        key = identity.key_for(spec.owner)
        if not key:
            raise Denied(NO_CONTACT)
    fields = effective_fields(spec, config)
    if not fields:
        raise Denied(NOT_ENABLED)
    filters: list[tuple[str, str, object]] = [(spec.company_field, "=", identity.company)]
    if spec.owner != "company":         # a catalogue skill has no contact key: the Company filter is the only scope
        filters.append((spec.owner_field, "=", key))
    filters.extend(spec.forced)
    values = args.model_dump()
    for arg, fieldname in spec.arg_filters:
        if values.get(arg):
            filters.append((fieldname, "=", values[arg]))
    for arg, fieldname in spec.like_args:
        text = re.sub(r"[%_\\]", " ", str(values.get(arg) or "")).strip()   # no wildcards from the model
        if text:
            filters.append((fieldname, "like", f"%{text}%"))
    for arg, value, extra in spec.enum_filters:
        if values.get(arg) == value:
            filters.extend(extra)
    if spec.time_arg:
        arg, fieldname = spec.time_arg
        if values.get(arg) == "upcoming":
            filters.append((fieldname, ">=", now_iso))
        elif values.get(arg) == "past":
            filters.append((fieldname, "<", now_iso))
    limit = min(spec.max_rows, config.max_rows or spec.max_rows)
    return Query(spec.doctype, tuple(filters), fields, spec.order_by, limit)


def check_caps(config: SkillConfig, calls_today: int, calls_in_conversation: int) -> None:
    if calls_in_conversation >= MAX_CALLS_PER_CONVERSATION:
        raise Denied(CAP_CONVERSATION)
    if calls_today >= (config.daily_cap or DEFAULT_DAILY_CAP):
        raise Denied(CAP_DAILY)


_OWN = {"my", "mine", "আমার", "আমি", "আমাদের"}
_RECORD = {"order", "orders", "invoice", "invoices", "bill", "payment", "paid", "delivery", "delivered", "shipment",
           "tracking", "booking", "appointment", "meeting", "ticket", "request", "enquiry", "inquiry", "status",
           "subscription", "plan", "অর্ডার", "ইনভয়েস", "বিল", "পেমেন্ট", "ডেলিভারি", "অ্যাপয়েন্টমেন্ট", "মিটিং",
           "স্ট্যাটাস", "টিকিট", "সাবস্ক্রিপশন", "প্যাকেজ"}
_OWN_TOKENS = {t for w in _OWN for t in normalise(w)}
_RECORD_TOKENS = {t for w in _RECORD for t in normalise(w)}


def wants_own_records(question: str) -> bool:
    """A cheap rule before any model call: does the message ask about the writer's *own* records ("my order")? A general
    question ("how long does delivery take") stays with the help articles and never touches the identity checks."""
    tokens = set(normalise(question))
    return bool(tokens & _OWN_TOKENS) and bool(tokens & _RECORD_TOKENS)


def _format(value: object, kind: str) -> str:
    if value in (None, ""):
        return "-"
    if kind == "money":
        try:
            return f"{float(value):,.2f}"
        except (TypeError, ValueError):
            return "-"
    if kind == "number":
        try:
            return f"{float(value):g}"
        except (TypeError, ValueError):
            return "-"
    return " ".join(str(value).split())[:MAX_VALUE_CHARS]


@dataclass
class Rendered:
    text: str
    rows: int
    truncated: bool = False
    fields: tuple[str, ...] = field(default_factory=tuple)


def render_rows(spec: DataSkill, fields: tuple[str, ...], rows: list[dict], neutralise) -> Rendered:
    """Plain lines for the model and the answer check: only allowed fields, short values, a size cap."""
    labels = {f.name: f for f in spec.fields if f.name in fields}
    lines, total, truncated = [], 0, False
    for i, row in enumerate(rows[: spec.max_rows], 1):
        parts = [f"{labels[n].label}: {neutralise(_format(row.get(n), labels[n].kind), MAX_VALUE_CHARS)}" for n in fields]
        line = f"{i}. " + "; ".join(parts)
        if total + len(line) > spec.max_chars:
            truncated = True
            break
        total += len(line)
        lines.append(line)
    return Rendered("\n".join(lines), len(lines), truncated or len(rows) > spec.max_rows, fields)
