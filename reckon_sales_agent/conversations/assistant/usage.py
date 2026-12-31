"""Support AI usage: reserve, answer audit rows, hand-over, auto-resolve cron, worker entry. Owner: CA4.

Every model call goes through ``reserve_ai`` first (the Company's monthly "Support AI Call" limit, a daily cap and a
per-conversation safety cap); when the limit is used up the assistant hands the conversation to a person with a plain
reason. ``run_for_message`` is the one worker entry: it re-checks Company ownership, permission and budget, runs the
graph, and then does what the decision says through the Conversations services (``messages.queue_assistant_reply``,
``service.*``). The assistant never writes to the database around those services.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from reckon_sales_agent.conversations.errors import QuotaExceeded
from reckon_sales_agent.conversations.types import AssistantAnswer, SendDecision, SendFacts

ACTOR = "assistant"
NEEDS_HUMAN_LABEL = "needs-human"
DEFAULT_DAILY_CAP = 0                # 0 = no daily cap beyond the monthly limit
MAX_CALLS_PER_CONVERSATION_DAY = 60
AWAY_REPEAT_HOURS = 12
HANDOFF_TEXT = {"en": "Thanks for your message. A member of our team will reply to you soon.",
                "bn": "আপনার বার্তার জন্য ধন্যবাদ। আমাদের টিমের একজন শীঘ্রই আপনাকে উত্তর দেবেন।"}


@dataclass(frozen=True)
class Ref:
    doctype: str
    name: str


# --------------------------------------------------------------------------- pure rules

def eligible_for_auto_resolve(conv: dict, messages: list[dict], now: datetime, hours: int) -> bool:
    """Design 10.8. ``conv``: status, handoff_reason, labels (list of titles), csat_rating (int or None).
    ``messages``: oldest first, each {type, sender_type, delivery_status, at, ai_decision}. True only when:

    * the conversation is Open, with no hand-over, no needs-human label and no low rating;
    * the assistant answered and no person ever wrote an outgoing reply;
    * every assistant answer was sent under Auto reply or approved by a person (not a lone unapproved draft);
    * the last message is the assistant's, sent, and nothing at all happened for ``hours``.
    """
    if conv.get("status") != "Open" or conv.get("handoff_reason") or NEEDS_HUMAN_LABEL in (conv.get("labels") or []):
        return False
    if conv.get("csat_rating") is not None and int(conv["csat_rating"]) <= 2:
        return False
    visible = [m for m in messages if m.get("type") in ("Incoming", "Outgoing")]
    if not visible:
        return False
    if any(m["type"] == "Outgoing" and m.get("sender_type") == "Agent" for m in visible):
        return False
    assistant = [m for m in visible if m["type"] == "Outgoing" and m.get("sender_type") == "Assistant"]
    if not assistant or any(m.get("delivery_status") in ("Draft", "Pending approval", "Failed", "Cancelled")
                            for m in assistant):
        return False
    last = visible[-1]
    if last["type"] != "Outgoing" or last.get("sender_type") != "Assistant" or last.get("delivery_status") not in (
            "Queued", "Sent", "Delivered", "Read"):
        return False
    return now - last["at"] >= timedelta(hours=max(int(hours), 1))


def static_facts(company: str, ctx) -> SendFacts:
    """Facts for sending one of the Company's fixed texts (hand-over message, away message): it needs no sources, so the
    answer-only conditions are met; every other condition of the policy still applies."""
    s = ctx.settings
    return SendFacts(
        company=company, inbox_mode=ctx.inbox_mode, conversation_ai_mode=ctx.conversation_ai_mode,  # type: ignore[arg-type]
        auto_reply_enabled=bool(s.get("auto_reply_enabled")), inside_business_hours=ctx.inside_business_hours,
        require_business_hours=ctx.require_business_hours, kill_switch=ctx.kill_switch, contact_blocked=ctx.contact_blocked,
        suppressed=ctx.suppressed, consent_withdrawn=ctx.consent_withdrawn, channel_allows_auto=ctx.channel_allows_auto,
        topic_blocked=False, sensitive=False, verified=True, citations=1, min_citations=1, ai_turns_used=0,
        ai_turns_max=1, quota_ok=True)


def handoff_message_for(settings: dict, language: str) -> str:
    text = str(settings.get("handoff_message") or "").strip()
    return text[:500] or HANDOFF_TEXT.get(language, HANDOFF_TEXT["en"])


def handoff_note(reason_text: str, question: str, passage_titles: list[str]) -> str:
    """The private note an agent reads first. Plain text; the customer's words are quoted, shortened."""
    lines = [f"The assistant handed this conversation over. Reason: {reason_text}",
             f"Customer asked: “{' '.join(question.split())[:300]}”"]
    if passage_titles:
        lines.append("Closest articles found: " + "; ".join(dict.fromkeys(t for t in passage_titles if t))[:300])
    else:
        lines.append("No article or document matched the question.")
    return "\n".join(lines)


# --------------------------------------------------------------------------- cost and the "Support test" label

SUPPORT_FEATURE = "support_answer"
TEST_LABEL = "Support test"
ANSWER_LABEL = "Support answer"


def estimate_cost(model: str, tokens_in: int, tokens_out: int, table: dict | None = None) -> float:
    """Estimated dollars for one answer from its token counts and the price table (0.0 when the model has no price).

    The counts on an answer row are estimates (a quarter of the characters), so the cost is an estimate too. The real
    figures from the provider are added to the usage ledger row by ``usage.record_ai_usage``."""
    from reckon_sales_agent.providers import ai_pricing

    cost = ai_pricing.cost_usd(str(model or ""), ai_pricing.Tokens(input=max(int(tokens_in or 0), 0),
                                                                  output=max(int(tokens_out or 0), 0)), table)
    return float(cost or 0.0)


def usage_label(feature: str | None, reference_name: str | None) -> str:
    """What a Support AI ledger row was for: a test in the test console has no conversation to point at."""
    if (feature or "") not in ("", SUPPORT_FEATURE):
        return ""
    return ANSWER_LABEL if reference_name else TEST_LABEL


def split_support_usage(rows: list[dict]) -> dict:
    """Sum ledger rows (feature, reference_name, quantity, cost_usd, input_tokens, output_tokens) into answers and tests."""
    out = {"answers": {"calls": 0, "cost": 0.0, "tokens_in": 0, "tokens_out": 0},
           "tests": {"calls": 0, "cost": 0.0, "tokens_in": 0, "tokens_out": 0}}
    for row in rows:
        bucket = out["tests" if usage_label(row.get("feature"), row.get("reference_name")) == TEST_LABEL else "answers"]
        bucket["calls"] += int(row.get("quantity") or 0)
        bucket["cost"] = round(bucket["cost"] + float(row.get("cost_usd") or 0), 6)
        bucket["tokens_in"] += int(row.get("input_tokens") or 0)
        bucket["tokens_out"] += int(row.get("output_tokens") or 0)
    return out


# --------------------------------------------------------------------------- meter and audit rows

def _frappe():
    import frappe

    return frappe


def reserve_ai(company: str, conversation: str | None, reference: Any = None) -> None:
    """Count one support AI call before it is made. Raises ``QuotaExceeded`` when the monthly limit, the daily cap or the
    per-conversation safety cap is used up."""
    from reckon_sales_agent import usage
    from reckon_sales_agent.constants import USAGE_SUPPORT_AI

    frappe = _frappe()
    from frappe.utils import get_datetime, today

    daily = int(frappe.db.get_value("Conv Assistant Settings", {"company": company}, "daily_ai_cap") or DEFAULT_DAILY_CAP)
    start = get_datetime(today())
    if daily and frappe.db.count("Sales Usage Ledger", {"company": company, "usage_type": USAGE_SUPPORT_AI,
                                                        "creation": [">=", start]}) >= daily:
        raise QuotaExceeded("The daily AI limit for support is used up. It resets tomorrow.")
    if conversation and frappe.db.count("Sales Usage Ledger", {
            "company": company, "usage_type": USAGE_SUPPORT_AI, "reference_doctype": "Sales Conversation",
            "reference_name": conversation, "creation": [">=", start]}) >= MAX_CALLS_PER_CONVERSATION_DAY:
        raise QuotaExceeded("This conversation reached its daily AI limit.")
    ref = reference or (Ref("Sales Conversation", conversation) if conversation else None)
    try:
        usage.reserve(company, USAGE_SUPPORT_AI, 1, ref)
    except usage.QuotaExceeded:
        raise QuotaExceeded("The monthly support AI limit is used up. A person will answer instead.") from None


class SupportMeter:
    """The meter the skill runner calls: ``reserve`` before each model call, ``record`` after. Counts only; it keeps no text."""

    def __init__(self, company: str, conversation: str | None):
        self.company, self.conversation = company, conversation
        self.calls = self.chars_in = self.chars_out = 0
        self.model = ""

    def reserve(self) -> bool:
        try:
            reserve_ai(self.company, self.conversation)
        except QuotaExceeded:
            return False
        self.calls += 1
        return True

    def record(self, skill: str, model: str, ok: bool, input_chars: int, output_chars: int, latency_ms: int,
               note: str = "") -> None:
        self.chars_in += input_chars
        self.chars_out += output_chars
        if model:
            self.model = model


def record_answer(company: str, **fields) -> str:
    """Write one ``Conv AI Answer`` (the audit row of an assistant output). Long text is cut; the company is the caller's."""
    frappe = _frappe()
    fields = {k: v for k, v in fields.items() if v is not None}
    for key, limit in (("question_text", 2000), ("answer_text", 4000), ("decision_reason", 140), ("handoff_reason", 140),
                       ("verification_issues", 500), ("trace_id", 140), ("skill_pin", 140)):
        if key in fields:
            fields[key] = str(fields[key])[:limit]
    doc = frappe.get_doc({"doctype": "Conv AI Answer", "company": company, **fields})
    doc.flags.ignore_permissions = True
    doc.insert()
    return doc.name


def update_answer(company: str, answer: str, **fields) -> None:
    frappe = _frappe()
    if answer and frappe.db.get_value("Conv AI Answer", answer, "company") == company:
        frappe.db.set_value("Conv AI Answer", answer, fields, update_modified=False)


def usage_summary(company: str) -> dict:
    """The meter and this month's counts for the Support assistant page."""
    from reckon_sales_agent import usage
    from reckon_sales_agent.constants import USAGE_SUPPORT_AI

    frappe = _frappe()
    from frappe.utils import get_first_day, nowdate

    first = get_first_day(nowdate())
    counts = {}
    for decision in ("Sent", "Drafted", "Handed off", "Blocked"):
        counts[decision] = frappe.db.count("Conv AI Answer", {"company": company, "decision": decision,
                                                              "creation": [">=", first]})
    rows = frappe.get_all("Sales Usage Ledger", filters={"company": company, "usage_type": USAGE_SUPPORT_AI,
                                                         "period": usage.current_period()},
                          fields=["feature", "reference_name", "quantity", "cost_usd", "input_tokens", "output_tokens"],
                          limit=5000)
    return {"used": usage.get_used(company, USAGE_SUPPORT_AI), "limit": usage.get_limit(company, USAGE_SUPPORT_AI),
            "answers": counts, "period": usage.current_period(), "spend": split_support_usage(rows)}


# --------------------------------------------------------------------------- hand-over and sending

def _label(company: str) -> str:
    """The company's ``needs-human`` label (name), created on first use."""
    frappe = _frappe()
    name = frappe.db.get_value("Conv Label", {"company": company, "title": NEEDS_HUMAN_LABEL}, "name")
    if name:
        return name
    doc = frappe.get_doc({"doctype": "Conv Label", "company": company, "title": NEEDS_HUMAN_LABEL, "colour": "red",
                          "description": "The assistant handed this conversation to a person."})
    doc.flags.ignore_permissions = True
    doc.insert()
    return doc.name


def send_static(company: str, conversation: str, text: str, ports, language: str, kind: str) -> str | None:
    """Queue one of the Company's fixed texts if the policy lets anything go out here. Returns the message name or None."""
    from reckon_sales_agent.conversations import messages
    from reckon_sales_agent.conversations.assistant.policy import decide_send
    from reckon_sales_agent.conversations.assistant.whatsapp import apply_whatsapp_policy

    decision = decide_send(static_facts(company, ports.ctx))
    if ports.ctx.whatsapp is not None:      # WhatsApp: the same extra gates apply to the fixed texts (test mode, window, new contact)
        decision = apply_whatsapp_policy(decision, ports.ctx.whatsapp)
    if decision.outcome not in ("auto", "draft") or not text:
        return None
    note = AssistantAnswer(answer_id="", text=text, citations=(), decision=decision, language=language, handoff_reason=None)
    try:
        outcome = messages.queue_assistant_reply(company, conversation, note, decision)
    except Exception:  # noqa: BLE001 - a fixed text failing must not stop the hand-over itself
        _frappe().log_error(title=f"Assistant could not queue its {kind} message")
        return None
    return outcome.message or None


def _tell_people(company: str, conversation: str, team: str | None) -> None:
    """Bell, phone and email for the inbox's team; with no team, whoever has the chat, else the managers."""
    from reckon_sales_agent.conversations import service

    message = "The assistant needs a person on a conversation."
    if team:
        service.notify_team(company, conversation, team, message, email="handoff")
        return
    from reckon_sales_agent.agents.digest import managers
    from reckon_sales_agent.conversations import assignment, notify
    from reckon_sales_agent.usage import get_settings

    row = _frappe().db.get_value("Sales Conversation", conversation, ["assigned_to", "inbox"], as_dict=True) or {}
    users = [row.get("assigned_to")] if row.get("assigned_to") else (
        assignment._members(company, row.get("inbox"), None) or managers(company, get_settings(company)))
    for user in users[:50]:
        notify.notify(company, user, "handoff", conversation, message, email="handoff")


def _give_to_team(company: str, conversation: str, team: str | None) -> None:
    """Put the conversation in the team's queue without the usual assignment alert: ``_tell_people`` tells them why instead."""
    from reckon_sales_agent.conversations import service

    if team:
        service.authorize(company, ACTOR, "assign", conversation)
        service.assign_internal(company, conversation, ACTOR, None, team, tell_team=False)


def hand_over(company: str, conversation: str, reason: str, ports, answer: AssistantAnswer, language: str) -> None:
    """Tag, note, queue and tell the team, then send the fixed hand-over text if allowed. The assistant stays quiet while a
    person is waited for (``take_back_unanswered`` ends the wait); with a wait of 0 it keeps answering until a person writes."""
    from reckon_sales_agent.conversations import messages, service
    from reckon_sales_agent.conversations.assistant.policy import reason_text

    frappe = _frappe()
    ctx = ports.ctx
    conv = service.own(company, "Sales Conversation", conversation, ["name", "inbox", "status", "handoff_reason"])
    inbox = frappe.db.get_value("Conv Inbox", conv["inbox"], ["default_team"], as_dict=True) if conv.get("inbox") else None
    why = reason_text(reason)
    told = conv["status"] == "Open" and conv.get("handoff_reason") == why[:140]  # the team already knows
    for step in () if told else (lambda: service.add_label(company, conversation, _label(company), ACTOR),
                 lambda: service.set_status(company, conversation, "Open", ACTOR) if conv["status"] != "Open" else None,
                 lambda: _give_to_team(company, conversation, (inbox or {}).get("default_team")),
                 lambda: messages.add_note(company, conversation, ACTOR, handoff_note(
                     why, ctx.question, [p.title for p in getattr(ports, "last_passages", [])])),
                 lambda: _tell_people(company, conversation, (inbox or {}).get("default_team"))):
        try:
            step()
        except Exception:  # noqa: BLE001 - one failed step must not hide the others
            frappe.log_error(title="Assistant hand-over step failed")
    frappe.db.set_value("Sales Conversation", conversation, {"handoff_reason": why[:140]})
    if _human_wait(ctx.settings):
        frappe.db.set_value("Sales Conversation", conversation, "ai_mode", "Human only")
    send_static(company, conversation, handoff_message_for(ctx.settings, language), ports, language, "hand-over")
    service.audit(company, conversation, "assistant_handoff", ACTOR, "Assistant", {"reason": reason, "answer": answer.answer_id})


def _human_wait(settings) -> int:
    value = settings.get("human_wait_minutes")
    return 5 if value is None else int(value)


def take_back_unanswered(now: datetime | None = None) -> int:
    """Scheduler entry, every minute: a customer has waited for a person longer than the Company allows, so the assistant
    answers again. Returns how many. The hand-over stays flagged for the team (``handoff_reason``, ``waiting_since``)."""
    frappe = _frappe()
    from reckon_sales_agent import usage
    from reckon_sales_agent.conversations import service

    now = service.as_utc(now) if now else service.utcnow()
    oldest = service.to_site(now - timedelta(hours=24))  # never wake up old chats
    done = 0
    for settings in frappe.get_all("Conv Assistant Settings", filters={"enabled": 1},
                                  fields=["company", "human_wait_minutes"], limit=500):
        company, wait = settings["company"], _human_wait(settings)
        if not wait:
            continue  # no waiting after a hand-over, and a chat a person holds stays theirs
        try:
            usage.assert_entitled(company)
        except Exception:  # noqa: BLE001 - not subscribed: skip this Company
            continue
        cutoff = service.to_site(now - timedelta(minutes=wait))
        for conv in frappe.get_all("Sales Conversation", filters={"company": company, "status": "Open", "ai_mode": "Human only",
                                                                  "waiting_since": ["<=", cutoff],
                                                                  "last_inbound_at": [">=", oldest]},
                                   fields=["name", "inbox"], order_by="waiting_since asc", limit=50):
            last = frappe.get_all("Sales Chat Message", filters={"company": company, "conversation": conv["name"], "private": 0},
                                  fields=["name", "message_type"], order_by="creation desc", limit=1)
            if not last or last[0]["message_type"] != "Incoming":
                continue
            if frappe.db.get_value("Conv Inbox", conv["inbox"], "assistant_mode") in (None, "", "Off"):
                continue
            frappe.db.set_value("Sales Conversation", conv["name"], "ai_mode", "Company default")
            service.request_assistant(company, conv["name"], last[0]["name"])
            done += 1
    return done


def send_away_message(company: str, conversation: str, ports, language: str) -> None:
    """Outside business hours the Company's fixed away message is sent (once per 12 hours), never AI text."""
    frappe = _frappe()
    inbox = frappe.db.get_value("Sales Conversation", conversation, "inbox")
    text = (frappe.db.get_value("Conv Inbox", inbox, "away_message") or "").strip() if inbox else ""
    key = f"rsa_away:{conversation}"
    if not text or frappe.cache.get_value(key):
        return
    if send_static(company, conversation, text[:500], ports, language, "away"):
        frappe.cache.set_value(key, "1", expires_in_sec=AWAY_REPEAT_HOURS * 3600)


def audit_whatsapp_reply(company: str, conversation: str, answer: AssistantAnswer, decision: SendDecision, status: str, ports) -> None:
    """One audit entry per assistant reply on WhatsApp: what answered, from which sources, and whether it was sent, kept as a
    dry run, or is waiting for approval. Ids and codes only, never the message text."""
    from reckon_sales_agent.conversations import service
    from reckon_sales_agent.conversations.assistant.whatsapp import reply_mode

    sources = sorted({f"{p.ref_doctype}:{p.ref_name}" for p in getattr(ports, "last_passages", [])})[:5]
    service.audit(company, conversation, "assistant_whatsapp_reply", ACTOR, "Assistant",
                  {"answer": answer.answer_id, "mode": reply_mode(status, decision), "sources": sources,
                   "reasons": list(decision.reasons)[:5]})


def move_sale_on(company: str, conversation: str, message: str, reply: str) -> None:
    """Tell the sales journey about an exchange once the reply is stored (frozen contract). Never breaks the reply: whatever
    it wrote before failing is rolled back on its own.
    ``message`` is the customer's Sales Chat Message name, ``reply`` the words we answered with."""
    from reckon_sales_agent.conversations.assistant import journey

    frappe = _frappe()
    try:
        frappe.db.savepoint("rsa_journey")
        journey.after_reply(company, conversation, message, reply)
    except Exception:  # noqa: BLE001 - the reply is already stored
        try:
            frappe.db.rollback(save_point="rsa_journey")
        except Exception:  # noqa: BLE001 - nothing to roll back to
            pass
        frappe.log_error(title="Assistant could not move the sale on")


def run_for_message(company: str, conversation: str, message: str) -> None:
    """Worker entry for one customer message. Re-checks Company ownership, the customer message itself, budget and policy;
    then answers, drafts or hands over. Safe to run twice for the same message (the second run does nothing)."""
    from reckon_sales_agent import job_guard

    frappe = _frappe()
    try:
        job_guard.require_company_context(company, getattr(frappe.session, "user", None))
    except job_guard.JobRefused as exc:
        frappe.logger("rsa_jobs").info("assistant job refused: %s", exc)
        return
    from reckon_sales_agent import usage
    from reckon_sales_agent.conversations import messages, service
    from reckon_sales_agent.conversations.assistant import aftersale, graph
    from reckon_sales_agent.conversations.assistant.answer import customer_text
    from reckon_sales_agent.conversations.assistant.frappe_ports import FrappePorts

    usage.assert_entitled(company)
    service.own(company, "Sales Conversation", conversation)
    row = frappe.db.get_value("Sales Chat Message", {"name": message, "company": company, "conversation": conversation},
                              ["name", "message_type", "sender_type"], as_dict=True)
    if not row or row.message_type != "Incoming" or row.sender_type not in ("Contact", None, ""):
        return
    if frappe.db.exists("Conv AI Answer", {"company": company, "conversation": conversation, "message": message,
                                           "mode": ["!=", "Copilot"]}):
        return
    ports = FrappePorts(company, conversation)
    answer = graph.run_answer(company, conversation, message, frappe.generate_hash(length=16), ports)
    reviewed = aftersale.review(company, conversation, message, ports.ctx.question, answer)
    if reviewed is not answer:       # a reported problem: recorded for the team, and a person answers it
        answer = reviewed
        if answer.answer_id:
            update_answer(company, answer.answer_id, decision="Handed off", answer_text="",
                          handoff_reason=answer.handoff_reason, decision_reason=answer.handoff_reason)
    decision = answer.decision
    ctx = ports.ctx
    if decision.outcome in ("auto", "draft"):
        full = replace(answer, text=customer_text(answer, ctx.base_url, ctx.allowed_hosts))
        outcome = messages.queue_assistant_reply(company, conversation, full, decision)
        shown = {"Queued": "Sent", "Pending approval": "Drafted"}.get(outcome.status, "Blocked")
        changed = {"decision": shown, "message": outcome.message or message}
        if outcome.status != "Queued":       # sent as decided: keep the reason already recorded (it says why it fell back)
            changed["decision_reason"] = (outcome.reason or ", ".join(decision.reasons))[:140]
        update_answer(company, answer.answer_id, **changed)
        if outcome.message:
            move_sale_on(company, conversation, message, answer.text)
        if "outside_business_hours" in decision.reasons:
            send_away_message(company, conversation, ports, answer.language)
        if ctx.whatsapp is not None:
            audit_whatsapp_reply(company, conversation, answer, decision, outcome.status, ports)
    elif decision.outcome == "handoff":
        hand_over(company, conversation, answer.handoff_reason or "needs_human", ports, answer, answer.language)
    # "block": the assistant stays quiet (kill switch, off, copilot only, human only, contact blocked)


# --------------------------------------------------------------------------- auto-resolve (cron)

def auto_resolve_due(now: datetime | None = None) -> int:
    """Scheduler entry, every five minutes: resolve idle conversations the assistant handled alone. Returns how many."""
    frappe = _frappe()
    from reckon_sales_agent import usage
    from reckon_sales_agent.conversations import service

    now = service.as_utc(now) if now else service.utcnow()
    done = 0
    for settings in frappe.get_all("Conv Assistant Settings", filters={"enabled": 1, "auto_resolve_enabled": 1},
                                  fields=["company", "auto_resolve_after_hours"], limit=500):
        company = settings["company"]
        try:
            usage.assert_entitled(company)
        except Exception:  # noqa: BLE001 - not subscribed: skip this Company
            continue
        hours = int(settings.get("auto_resolve_after_hours") or 24)
        cutoff = service.to_site(now - timedelta(hours=hours))
        for conv in frappe.get_all("Sales Conversation", filters={"company": company, "status": "Open",
                                                                  "last_activity_at": ["<=", cutoff]},
                                   fields=["name", "status", "handoff_reason"], order_by="last_activity_at asc", limit=50):
            if _resolve_one(company, conv, now, hours):
                done += 1
    return done


def _resolve_one(company: str, conv: dict, now: datetime, hours: int) -> bool:
    frappe = _frappe()
    from reckon_sales_agent.conversations import messages, service

    rows = frappe.get_all("Sales Chat Message", filters={"company": company, "conversation": conv["name"]},
                          fields=["message_type", "sender_type", "delivery_status", "sent_at", "creation"],
                          order_by="creation asc", limit=500)
    msgs = [{"type": r["message_type"], "sender_type": r["sender_type"], "delivery_status": r["delivery_status"],
             "at": service.as_utc(r["sent_at"] or r["creation"])} for r in rows]
    labels = frappe.get_all("Conv Conversation Label", filters={"company": company, "conversation": conv["name"]},
                            pluck="label", limit=50)
    titles = [frappe.db.get_value("Conv Label", name, "title") or name for name in labels]
    rating = frappe.db.get_value("Conv CSAT", {"company": company, "conversation": conv["name"]}, "rating")
    facts = {"status": conv["status"], "handoff_reason": conv.get("handoff_reason"), "labels": titles, "csat_rating": rating}
    if not eligible_for_auto_resolve(facts, msgs, now, hours):
        return False
    try:
        service.set_status(company, conv["name"], "Resolved", ACTOR)
        messages.add_activity(company, conv["name"], f"Resolved automatically by the assistant after {hours} hours "
                              "without a reply. A new message from the customer reopens it.", ACTOR)
        return True
    except Exception:  # noqa: BLE001 - one conversation failing must not stop the sweep
        frappe.log_error(title="Assistant auto-resolve failed for one conversation")
        return False


__all__ = ["SendDecision", "SupportMeter", "auto_resolve_due", "reserve_ai", "record_answer", "run_for_message"]
