"""Run one data skill for the Support assistant: choose, check, look up, audit. Owner: data-skills lane.

``lookup`` is the whole pipeline and takes a backend port, so it is tested with an in-memory fake and no Frappe:

    rule check (own records?) -> identity + enabled skills -> model picks a skill name and arguments -> guard (registry,
    arguments, verified contact, caps) -> one forced-filter query -> plain rows -> audit row (no values)

The model only ever sees the skill catalogue and the customer's words and answers with a name and whitelisted arguments.
It never supplies a Company, a user, a table or a filter. The result goes back to the graph as one ``Passage`` that is
quoted as data and cited as "From your records".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from reckon_sales_agent.conversations.assistant import data_guard as guard
from reckon_sales_agent.conversations.assistant import data_registry as registry
from reckon_sales_agent.conversations.assistant.data_guard import (
    Denied,
    Identity,
    Query,
    SkillConfig,
)
from reckon_sales_agent.conversations.assistant.identity_proof import proven_contact
from reckon_sales_agent.conversations.assistant.skill_runner import (
    QUOTA_NOTE,
    SupportSkillRunner,
    neutralise,
)
from reckon_sales_agent.conversations.types import Passage

PICK_SKILL = "support-data-pick"
ANSWER_SKILL = "support-data-answer"
AUDIT_EVENT = "data_skill:"            # + skill name; one Conv Audit Event per attempt, ids and codes only
SOURCE_NOTE = {"en": "(From your records.)", "bn": "(আপনার রেকর্ড থেকে।)"}
CATALOGUE_NOTE = {"en": "(From our catalogue.)", "bn": "(আমাদের ক্যাটালগ থেকে।)"}
Status = Literal["none", "ok", "empty", "denied", "failed"]


class PickOut(BaseModel):
    skill: str = Field(max_length=40)
    args: dict = Field(default_factory=dict)


class DataBackend(Protocol):
    def identity(self) -> Identity: ...

    def configs(self) -> dict[str, SkillConfig]: ...

    def fetch(self, query: Query) -> list[dict]: ...

    def calls_today(self, skill: str) -> int: ...

    def calls_in_conversation(self) -> int: ...

    def audit(self, skill: str, outcome: str, reason: str, rows: int, arg_names: list[str]) -> None: ...

    def now_iso(self) -> str: ...


@dataclass
class DataOutcome:
    status: Status = "none"
    skill: str = ""
    reason: str = ""
    passage: Passage | None = None
    sensitive: bool = False
    auto_send: bool = False        # this Company allowed this skill's answers to skip approval (``Conv Data Skill.auto_send``)
    calls: int = 0
    chars_in: int = 0
    chars_out: int = 0
    skill_pin: str = ""


def enabled_skills(configs: dict[str, SkillConfig]) -> list[registry.DataSkill]:
    return [s for name, s in registry.SKILLS.items() if configs.get(name) and configs[name].enabled]


def to_passage(spec: registry.DataSkill, rendered: guard.Rendered, conversation: str, language: str) -> Passage:
    text = rendered.text + (" (more records exist; only the first are shown)" if rendered.truncated else "")
    return Passage(chunk=f"data:{spec.name}:{conversation}", ref_doctype="Data Skill", ref_name=spec.name,
                   title=f"{'From our catalogue' if spec.owner == 'company' else 'From your records'}: {spec.title}", heading=None, text=text, url=None, score=1.0, language=language)


def _history(history: list[tuple[str, str]]) -> str:
    return "\n".join(f"{who}: {' '.join(text.split())[:300]}" for who, text in history[-4:]) or "(no earlier messages)"


def choose(runner: SupportSkillRunner, skills: list[registry.DataSkill], question: str, history: list[tuple[str, str]],
           out: DataOutcome) -> PickOut | None:
    """The model's pick: a skill name (or "none") and arguments. Anything else it says is dropped by ``PickOut``."""
    values = {"catalogue": registry.catalog_text(skills), "conversation": _history(history), "question": question}
    run = runner.run(PICK_SKILL, values, frozenset({"conversation", "question"}), PickOut, "English", 300)
    out.calls, out.skill_pin = run.calls, run.skill_pin
    out.chars_in = sum(len(v) for v in values.values()) * max(run.calls, 1)
    if run.data is None:
        out.status, out.reason = "failed", "quota_exhausted" if run.note == QUOTA_NOTE else "data_pick_failed"
        return None
    out.chars_out = len(run.data.model_dump_json())
    return run.data


def lookup(backend: DataBackend, runner: SupportSkillRunner, question: str, history: list[tuple[str, str]],
           language: str, kill_switch: bool = False) -> DataOutcome:
    out = _lookup(backend, runner, question, history, language, kill_switch)
    if out.status in ("failed", "denied", "empty") and not guard.wants_own_records(question):
        # An ordinary question ("Do you have X?") that the catalogue could not answer goes on to the help articles. The
        # audit row stays; only "my order" questions are handed over for a failed, denied or empty lookup.
        out.status, out.reason = "none", ""
    return out


def _lookup(backend: DataBackend, runner: SupportSkillRunner, question: str, history: list[tuple[str, str]],
            language: str, kill_switch: bool) -> DataOutcome:
    out = DataOutcome()
    if kill_switch:
        return out
    configs = backend.configs()
    skills = enabled_skills(configs)
    if not skills:
        return out
    own = guard.wants_own_records(question)
    identity = backend.identity()
    if not own or not (identity.verified and identity.prospect):
        # A catalogue skill (owner "company") holds the Company's own public facts, so any message may reach it and a
        # visitor needs no verified contact. Records that belong to a contact need "my order" wording AND a verified contact.
        shared = [s for s in skills if s.owner == "company"]
        if own and not shared:
            # Decided before any model call: an unverified visitor never reaches a lookup, whatever they ask.
            return _end(backend, out, "denied", "", identity.blocked or (guard.UNVERIFIED if identity.prospect else guard.NO_CONTACT), 0, [])
        skills = shared
        if not skills:
            return out
    pick = choose(runner, skills, question, history, out)
    if pick is None:
        return _end(backend, out, "failed", "", out.reason, 0, [])
    name = pick.skill.strip()
    if name.lower() in ("none", ""):
        out.status = "none"
        return out
    spec = registry.get(name)
    config = configs.get(name)
    out.skill = name
    if spec is None or config is None or not config.enabled:
        return _end(backend, out, "denied", name[:40], guard.BAD_SKILL, 0, list(pick.args)[:8])
    out.sensitive = spec.sensitive
    out.auto_send = bool(config.auto_send)
    try:
        args = guard.parse_args(spec, pick.args)
        query = guard.build_query(spec, config, identity, args, backend.now_iso())
        guard.check_caps(config, backend.calls_today(name), backend.calls_in_conversation())
    except Denied as denied:
        return _end(backend, out, "denied", name, denied.code, 0, list(pick.args)[:8])
    try:
        rows = backend.fetch(query)
    except Exception as exc:  # noqa: BLE001 - a failed lookup hands over; only the class name is kept
        return _end(backend, out, "failed", name, type(exc).__name__[:60], 0, list(pick.args)[:8])
    rendered = guard.render_rows(spec, query.fields, rows, neutralise)
    if not rendered.rows:
        return _end(backend, out, "empty", name, "no_rows", 0, list(pick.args)[:8])
    out.passage = to_passage(spec, rendered, identity.conversation, language)
    return _end(backend, out, "ok", name, "", rendered.rows, list(pick.args)[:8])


def _end(backend: DataBackend, out: DataOutcome, status: Status, skill: str, reason: str, rows: int,
         arg_names: list[str]) -> DataOutcome:
    out.status, out.reason = status, reason
    try:
        backend.audit(skill or out.skill or "-", status, reason, rows, arg_names)
    except Exception:  # noqa: BLE001 - the audit never changes the outcome; a failed one is still visible in the log
        import logging

        logging.getLogger(__name__).warning("data skill audit row failed")
    return out


# --------------------------------------------------------------------------- the real backend (Frappe)

class FrappeDataBackend:
    """Reads through the ORM with the Company and the contact forced by ``data_guard.build_query``. Never SQL strings."""

    def __init__(self, company: str, conversation: str):
        self.company, self.conversation = company, conversation
        self._identity: Identity | None = None

    def now_iso(self) -> str:
        from frappe.utils import now_datetime

        return str(now_datetime())

    def configs(self) -> dict[str, SkillConfig]:
        import frappe

        out: dict[str, SkillConfig] = {}
        if not frappe.db.exists("DocType", "Conv Data Skill"):      # not installed yet: every lookup stays off
            return out
        for row in frappe.get_all("Conv Data Skill", filters={"company": self.company, "enabled": 1},
                                  fields=["name", "skill", "max_rows", "daily_cap", "auto_send"], limit=50):
            if row["skill"] not in registry.SKILLS:
                continue
            allowed = frappe.get_all("Conv Data Skill Field", filters={"parent": row["name"], "parenttype": "Conv Data Skill"},
                                     pluck="fieldname", limit=40)
            out[row["skill"]] = SkillConfig(row["skill"], True, tuple(a for a in allowed if not guard.forbidden_field(a)),
                                            int(row["max_rows"] or 0), int(row["daily_cap"] or guard.DEFAULT_DAILY_CAP),
                                            bool(row.get("auto_send")))
        return out

    def identity(self) -> Identity:
        import frappe

        if self._identity:
            return self._identity
        conv = frappe.db.get_value("Sales Conversation", {"name": self.conversation, "company": self.company},
                                   ["prospect", "inbox", "visitor_session", "source_channel_ref"], as_dict=True) or {}
        prospect = conv.get("prospect")
        row = frappe.db.get_value("Sales Prospect", {"name": prospect, "company": self.company},
                                  ["email", "confirmed_at", "crm_lead", "do_not_contact"], as_dict=True) if prospect else None
        if not row:
            self._identity = Identity(self.company, self.conversation)
            return self._identity
        channel = frappe.db.get_value("Conv Inbox", conv["inbox"], "channel_type") if conv.get("inbox") else None
        proven = guard.is_verified(channel, bool(row.get("confirmed_at")), bool(conv.get("visitor_session")) and
                                   (channel or "Website") == "Website")
        opted_out = bool(row.get("do_not_contact"))
        verified = proven and not opted_out
        if not verified:
            self._identity = Identity(self.company, self.conversation, prospect, row.get("crm_lead"), None, False,
                                      blocked=guard.OPTED_OUT if proven and opted_out else "")
            return self._identity
        # Records outside the prospect (ERP orders, invoices) are matched only on what the channel itself proves.
        senders = frappe.get_all("Sales Chat Message", filters={"company": self.company, "conversation": self.conversation,
                                                                "message_type": "Incoming"},
                                 fields=["channel", "contact_id"])      # every sender: one stranger proves nothing
        email, phone = proven_contact(channel, conv.get("source_channel_ref"), row.get("email"),
                                      [(m["channel"], m["contact_id"]) for m in senders])
        customer, blocked = self._customer(email, phone)
        self._identity = Identity(self.company, self.conversation, prospect, row.get("crm_lead"), customer, True, phone, blocked)
        return self._identity

    def _customer(self, email: str | None, phone: str | None) -> tuple[str | None, str]:
        """The one ERP customer this verified contact is (by email, by phone), or none, or ambiguous. Never a guess."""
        import frappe

        if not frappe.db.exists("DocType", "Customer"):
            return None, ""
        by_email = frappe.get_all("Customer", filters={"email_id": email}, pluck="name", limit=3) if email else []
        return guard.pick_customer(by_email, guard.customers_matching_phone(phone, self._phone_candidates(phone)))

    @staticmethod
    def _phone_candidates(phone: str | None) -> list[tuple[str, str]]:
        """Customers (and the contacts linked to them) whose stored phone ends with the same four digits; the exact match is
        decided in Python by ``customers_matching_phone``."""
        import frappe

        key = guard.phone_key(phone)
        if not key:
            return []
        tail = f"%{key[-4:]}%"
        out = [(r["name"], r["mobile_no"]) for r in frappe.get_all(
            "Customer", filters=[["Customer", "mobile_no", "like", tail]], fields=["name", "mobile_no"], limit=50) if r.get("mobile_no")]
        if frappe.db.exists("DocType", "Contact Phone"):
            numbers = frappe.get_all("Contact Phone", filters=[["Contact Phone", "phone", "like", tail]],
                                     fields=["parent", "phone"], parent_doctype="Contact", limit=50)
            parents = sorted({n["parent"] for n in numbers})
            if parents:
                links = frappe.get_all("Dynamic Link", filters=[["Dynamic Link", "parent", "in", parents],
                                                                ["Dynamic Link", "link_doctype", "=", "Customer"]],
                                       fields=["parent", "link_name"], parent_doctype="Contact", limit=200)
                owner = {}
                for link in links:
                    owner.setdefault(link["parent"], []).append(link["link_name"])
                out += [(c, n["phone"]) for n in numbers for c in owner.get(n["parent"], [])]
        return out

    def fetch(self, query: Query) -> list[dict]:
        import frappe

        if not frappe.db.exists("DocType", query.doctype):
            return []
        filters = [[query.doctype, f, op, list(v) if isinstance(v, tuple) else v] for f, op, v in query.filters]
        return frappe.get_all(query.doctype, filters=filters, fields=list(query.fields), order_by=query.order_by,
                              limit_page_length=query.limit)

    def calls_today(self, skill: str) -> int:
        import frappe
        from frappe.utils import today

        return frappe.db.count("Conv Audit Event", {"company": self.company, "event": AUDIT_EVENT + skill,
                                                    "creation": [">=", today()]})

    def calls_in_conversation(self) -> int:
        import frappe
        from frappe.utils import today

        return frappe.db.count("Conv Audit Event", {"company": self.company, "conversation": self.conversation,
                                                    "event": ["like", AUDIT_EVENT + "%"], "creation": [">=", today()]})

    def audit(self, skill: str, outcome: str, reason: str, rows: int, arg_names: list[str]) -> None:
        from reckon_sales_agent.conversations import service

        service.audit(self.company, self.conversation, AUDIT_EVENT + skill, "Assistant", "Assistant",
                      {"outcome": outcome, "reason": reason, "rows": rows, "args": [str(a)[:30] for a in arg_names]})
