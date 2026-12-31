"""The real ports of the support graph: Company data from Frappe, search, the AI call, the audit row, the Drive store. Owner: CA4.

Everything here reads with the Company as a filter and treats the customer's text, the history and the knowledge as data.
The tests use fakes with the same methods (``tests/conv_fakes.py`` ``FakeLLM`` and the in-memory ports in the CA4 tests).
"""

from __future__ import annotations

import re
import secrets

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.conversations.assistant import data_guard, history, journey, retrieve
from reckon_sales_agent.conversations.assistant.fake_llm import FakeSupportLLM
from reckon_sales_agent.conversations.assistant.graph import Context
from reckon_sales_agent.conversations.assistant.skill_runner import SupportSkillRunner
from reckon_sales_agent.conversations.assistant.usage import (
    SupportMeter,
    estimate_cost,
    record_answer,
)
from reckon_sales_agent.conversations.assistant.whatsapp import WhatsAppFacts, parse_config
from reckon_sales_agent.media.skills import SkillRegistry
from reckon_sales_agent.providers.ai_pricing import load_table

AUTO_CHANNELS = ("Website", "Messenger", "Instagram")        # email never answers on its own (decision D5); WhatsApp only through its own switch (WA4)
_registry: SkillRegistry | None = None

SETTINGS_FIELDS = ["whatsapp_json", "enabled", "name_shown", "tone", "guidelines", "blocked_topics", "handoff_message",
                   "auto_reply_enabled", "auto_reply_inside_business_hours_only", "auto_reply_min_citations",
                   "max_ai_turns_per_conversation", "auto_resolve_enabled", "auto_resolve_after_hours", "copilot_enabled",
                   "languages", "banglish_reply", "retrieval_floor", "retrieval_mode", "synonyms", "allowed_link_domains",
                   "web_allowed_domains", "daily_ai_cap", "human_wait_minutes", "greeting_en", "greeting_bn", "bangla_for_bd_numbers"]
DEFAULTS = {"enabled": 0, "name_shown": "Assistant", "tone": "", "guidelines": "", "blocked_topics": "",
            "handoff_message": "", "auto_reply_enabled": 0, "auto_reply_inside_business_hours_only": 1,
            "auto_reply_min_citations": 1, "max_ai_turns_per_conversation": 8, "auto_resolve_enabled": 0,
            "auto_resolve_after_hours": 24, "copilot_enabled": 0, "languages": "en,bn", "banglish_reply": "Bangla",
            "retrieval_floor": 0, "retrieval_mode": "Keyword and Claude", "synonyms": "", "allowed_link_domains": "", "web_allowed_domains": "",
            "daily_ai_cap": 0, "human_wait_minutes": 5,
            "greeting_en": "", "greeting_bn": "", "bangla_for_bd_numbers": 0}


def skills() -> SkillRegistry:
    global _registry
    if _registry is None:
        _registry = SkillRegistry(group="conversations")
    return _registry


def settings_dict(company: str) -> dict:
    """The Company's assistant settings with defaults for anything unset (assistant off when no record exists)."""
    import frappe

    row = frappe.db.get_value("Conv Assistant Settings", {"company": company}, SETTINGS_FIELDS, as_dict=True) or {}
    out = dict(DEFAULTS)
    out.update({k: v for k, v in row.items() if v not in (None, "")})
    out["auto_reply_inside_business_hours_only"] = 1      # decision D5: cannot be relaxed
    return out


def get_support_llm(company: str, feature: str = "support_answer"):
    """The Company's AI provider, or the deterministic fake when the site is set to use it (``rsa_support_fake_llm`` in the
    site config, for the sandbox without a key). None when neither exists: the assistant hands over."""
    import frappe

    from reckon_sales_agent.providers.factory import get_llm

    llm = get_llm(company, feature)
    if llm is None and frappe.conf.get("rsa_support_fake_llm"):
        return FakeSupportLLM()
    return llm


def allowed_hosts(company: str, settings: dict) -> frozenset[str]:
    """Hosts a customer-facing answer may link to: this site, the Company's own listed domains and its portals' domains."""
    import frappe
    from frappe.utils import get_url

    from reckon_sales_agent.conversations.helpcenter.render import url_host

    hosts = {url_host(get_url())}
    for line in str(settings.get("allowed_link_domains") or "").replace(",", "\n").splitlines():
        line = line.strip().lower().removeprefix("https://").split("/")[0]
        if line:
            hosts.add(line)
    for domain in frappe.get_all("Help Portal", filters={"company": company, "published": 1}, pluck="custom_domain",
                                 limit=50):
        if domain:
            hosts.add(str(domain).strip().lower())
    return frozenset(h for h in hosts if h)


def https_url(url: str) -> str:
    """Links to customers use https for every real host (the site is behind a proxy that hides the scheme)."""
    from urllib.parse import urlsplit

    parts = urlsplit(url or "")
    if parts.scheme == "http" and (parts.hostname or "") not in ("localhost", "127.0.0.1") and not (parts.hostname or "").endswith(".localhost"):
        return "https://" + url.split("://", 1)[1]
    return url


class FrappePorts:
    def __init__(self, company: str, conversation: str):
        self.company, self.conversation = company, conversation
        self.ctx: Context | None = None
        self._message: str | None = None
        self.last_passages: list = []
        self._comment = False
        self.meter = SupportMeter(company, conversation)

    # -- Context
    def load(self, message: str) -> Context:
        import frappe
        from frappe.utils import get_url

        from reckon_sales_agent import usage
        from reckon_sales_agent.conversations import hours, messages, service

        self._message = message
        conv = service.own(self.company, "Sales Conversation", self.conversation, ["name", "inbox", "prospect", "ai_mode", "visitor_session"])
        msg = frappe.db.get_value("Sales Chat Message", {"name": message, "company": self.company,
                                                         "conversation": self.conversation},
                                  ["body_text", "text", "message_type", "kind"], as_dict=True)
        if not msg:
            raise PermissionDenied("You do not have access to that message.")
        inbox = (frappe.db.get_value("Conv Inbox", conv["inbox"], ["assistant_mode", "channel_type", "business_hours"],
                                     as_dict=True) if conv.get("inbox") else None) or {}
        settings = settings_dict(self.company)
        spec = hours.load_spec(self.company, inbox.get("business_hours"))
        inside = bool(spec) and hours.is_open(spec, service.utcnow())
        profile = frappe.db.get_value("Conv Contact Profile", {"company": self.company, "prospect": conv["prospect"]},
                                      ["blocked", "consent_state"], as_dict=True) if conv.get("prospect") else None
        policy = messages.policy_context(self.company, conv.get("prospect"))
        do_not_contact = bool(conv.get("prospect") and frappe.db.get_value("Sales Prospect", conv["prospect"],
                                                                           "do_not_contact"))
        self._comment = msg.kind == "Comment"       # a public reply: nothing from private chats or our records
        rows = history.current(self.company, self.conversation)
        said = history.for_writer(self.company, self.conversation, conv.get("prospect"),
                                  not self._comment and self._verified(conv, inbox), rows)
        whatsapp = self._whatsapp_facts(conv, inbox, settings) if inbox.get("channel_type") == "WhatsApp" else None
        turns = frappe.db.count("Conv AI Answer", {"company": self.company, "conversation": self.conversation,
                                                   "mode": ["!=", "Copilot"], "decision": ["in", ["Sent", "Drafted"]]})
        self.ctx = Context(
            settings=settings, inbox_mode=inbox.get("assistant_mode") or "Draft for approval",
            conversation_ai_mode=conv.get("ai_mode") or "Company default", channel=inbox.get("channel_type") or "Website",
            channel_allows_auto=(inbox.get("channel_type") or "Website") in AUTO_CHANNELS or bool(whatsapp and whatsapp.config.auto),
            inside_business_hours=inside,
            require_business_hours=True, kill_switch=bool(policy.get("kill_switch")),
            contact_blocked=bool(profile and profile.get("blocked")), suppressed=bool(policy.get("suppressed")) or do_not_contact,
            consent_withdrawn=bool(profile and profile.get("consent_state") == "Withdrawn"),
            question=(msg.body_text or msg.text or "")[:2000], history=said, ai_turns_used=turns,
            unanswered=self._trailing_incoming(history.turns(rows)), allowed_hosts=allowed_hosts(self.company, settings),
            base_url=https_url(get_url()), whatsapp=whatsapp,
            phone=self.contact_phone(conv.get("prospect")),
            new_chat=self._new_chat())
        usage.get_settings(self.company)       # creates the Company's settings row if missing (same as other modules)
        return self.ctx

    def contact_phone(self, prospect: str | None = None) -> str:
        """The number of the person in this conversation ("" when the channel has none)."""
        import frappe

        prospect = prospect or frappe.db.get_value(
            "Sales Conversation", {"name": self.conversation, "company": self.company}, "prospect")
        if not prospect:
            return ""
        return frappe.db.get_value("Sales Prospect", {"name": prospect, "company": self.company}, "phone") or ""

    def _new_chat(self) -> bool:
        """Nothing has been sent to them in this conversation for a day, so a greeting is due."""
        import frappe
        from frappe.utils import add_to_date, now_datetime

        return not frappe.db.count("Sales Chat Message", {
            "company": self.company, "conversation": self.conversation, "message_type": "Outgoing",
            "delivery_status": ["in", ["Queued", "Sent", "Delivered", "Read"]],
            "creation": [">=", add_to_date(now_datetime(), hours=-24)]})

    def _whatsapp_facts(self, conv: dict, inbox: dict, settings: dict) -> WhatsAppFacts:
        """The WhatsApp gates read fresh from the database in the worker: the owner's switches, the reply window, whether this
        contact has ever been written to, and the hourly counts. A missing or unreadable value always means the stricter answer."""
        import frappe
        from frappe.utils import add_to_date, now_datetime

        from reckon_sales_agent.conversations import messages, service

        config = parse_config(settings.get("whatsapp_json"), conv["inbox"])
        try:
            record, box = messages._conv(self.company, self.conversation), messages._inbox(self.company, conv["inbox"])
            window_open = bool(messages._window(self.company, record, box, service.utcnow()).open)
        except Exception:  # noqa: BLE001 - an unreadable window counts as closed
            window_open = False
        delivered = ["Queued", "Sent", "Delivered", "Read"]
        base = {"company": self.company, "message_type": "Outgoing", "delivery_status": ["in", delivered]}
        written = frappe.db.count("Sales Chat Message", {**base, "prospect": conv["prospect"]} if conv.get("prospect")
                                  else {**base, "conversation": self.conversation})
        hour_ago = add_to_date(now_datetime(), hours=-1)
        sent = {"company": self.company, "decision": "Sent", "mode": ["!=", "Copilot"], "creation": [">=", hour_ago]}
        return WhatsAppFacts(config=config, is_new_contact=not written, window_open=window_open,
                             auto_last_hour_conversation=frappe.db.count("Conv AI Answer", {**sent, "conversation": self.conversation}),
                             auto_last_hour_company=frappe.db.count("Conv AI Answer", sent))

    def _history(self) -> list[tuple[str, str]]:
        """This conversation only (the copilot shows it to a team member who may not see the person's other chats)."""
        return history.for_writer(self.company, self.conversation, None, False)

    def _verified(self, conv: dict, inbox: dict) -> bool:
        """Whether the channel proves who this is, so their other conversations may be read."""
        import frappe

        if not conv.get("prospect"):
            return False
        confirmed = frappe.db.get_value("Sales Prospect", {"name": conv["prospect"], "company": self.company},
                                        "confirmed_at")
        channel = inbox.get("channel_type") or "Website"
        return data_guard.is_verified(channel, bool(confirmed), bool(conv.get("visitor_session")) and channel == "Website")

    def journey(self) -> journey.Journey:
        """Where this person stands (frozen contract). Never stops a reply."""
        import frappe

        if not self.conversation or self._comment:
            return journey.Journey()
        try:
            return journey.context(self.company, self.conversation)
        except Exception:  # noqa: BLE001 - the contract says it never raises; a reply must not depend on that
            frappe.log_error(title="Assistant could not read where the customer stands")
            return journey.Journey()

    @staticmethod
    def _trailing_incoming(history: list[tuple[str, str]]) -> int:
        count = 0
        for who, _text in reversed(history):
            if who != "Customer":
                break
            count += 1
        return count

    # -- search, model, audit
    def search(self, query: str, language: str, k: int):
        self.last_passages = retrieve.search(self.company, query, language, k)
        return self.last_passages

    def overview(self, language: str, k: int):
        self.last_passages = retrieve.overview(self.company, language, k)
        return self.last_passages

    def runner(self) -> SupportSkillRunner:
        return SupportSkillRunner(skills(), get_support_llm(self.company), self.meter)

    def record(self, **fields) -> str:
        if "cost_estimate" not in fields:
            fields["cost_estimate"] = estimate_cost(self.meter.model, fields.get("tokens_in") or 0,
                                                    fields.get("tokens_out") or 0, load_table())
        return record_answer(self.company, conversation=self.conversation, message=self._message, **fields)

    def data(self):
        """The read-only data skill backend for this conversation (Company and contact are forced inside it)."""
        from reckon_sales_agent.conversations.assistant.data_skills import FrappeDataBackend

        return FrappeDataBackend(self.company, self.conversation)



class DriveDocumentStore:
    """Originals of uploaded documents live in the Company's Drive (Reference Media folder), nowhere else. The bytes pass
    through a job-scoped scratch directory that is deleted as soon as the upload is verified."""

    def put(self, company: str, name: str, mime: str, data: bytes) -> str:
        from reckon_sales_agent.storage import frappe_adapters as adapters
        from reckon_sales_agent.storage.schema import PURPOSE_REFERENCE
        from reckon_sales_agent.storage.service import file_sha256

        service, workspaces = adapters.build_service(), adapters.workspace_manager()
        if service.connection_status(company) != "connected":
            raise ValidationFailed("Connect Google Drive first (Integrations). Your documents are stored in your own Drive.")
        job = "kb-" + secrets.token_hex(8)
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:100].strip("._") or "document"
        path = workspaces.write(job, safe, [data])
        try:
            folder = service.ensure_folder(company, PURPOSE_REFERENCE, None)
            stored = service.upload(company, str(path), folder, f"kb:{job}", mime, file_sha256(str(path)))
            return stored.file_id
        finally:
            workspaces.release(job)

    def read(self, company: str, drive_file_id: str) -> bytes:
        from reckon_sales_agent.conversations.assistant.knowledge import MAX_DOCUMENT_BYTES
        from reckon_sales_agent.storage import frappe_adapters as adapters

        total, chunks = 0, []
        for chunk in adapters.build_service().open_stream(company, drive_file_id):
            total += len(chunk)
            if total > MAX_DOCUMENT_BYTES:
                raise ValidationFailed("That file is larger than 10 MB.")
            chunks.append(chunk)
        return b"".join(chunks)
