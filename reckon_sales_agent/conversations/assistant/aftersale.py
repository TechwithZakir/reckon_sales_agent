"""After-sale problems: notice them, open a task for the team, and leave the answer to a person.

``review`` is called by the answer job (``usage.run_for_message``) for every channel, after the graph has decided and before
anything is sent. It never raises and never sends. Order and invoice *questions* are not handled here: those are the data
skills (``data_skills``), which only ever read the verified contact's own records.
"""

from __future__ import annotations

from dataclasses import replace

from reckon_sales_agent.conversations.assistant.policy import _run_match, classify_intents
from reckon_sales_agent.conversations.helpcenter.search import normalise
from reckon_sales_agent.conversations.types import AssistantAnswer, SendDecision

REASON = "customer_problem"
EVENT = "aftersale_problem"
EXCERPT_CHARS = 500
MAX_PER_CONVERSATION_DAY = 3
SILENT_SKIP = frozenset({"contact_blocked", "human_only"})     # spam, or a person is already on it

# kind -> (task title, priority). The order is the order of checking: money first.
KINDS = {"refund": ("Refund request", "High"), "billing": ("Billing problem", "High"),
         "complaint": ("Complaint", "High"), "delivery": ("Delivery problem", "Medium"),
         "faulty": ("Damaged, wrong or faulty item", "Medium"), "problem": ("Problem reported", "Medium")}
_PHRASES = {
    "billing": ["charged twice", "double charged", "charged me twice", "overcharged", "wrong invoice", "wrong bill",
                "money was deducted", "money deducted", "দুইবার টাকা", "টাকা কেটে", "ভুল বিল", "ভুল ইনভয়েস"],
    "delivery": ["not received", "not yet received", "never received", "haven't received", "have not received",
                 "didn't receive", "did not receive", "not arrived", "never arrived", "didn't arrive", "did not arrive",
                 "hasn't arrived", "not delivered", "not been delivered", "delivery is late", "order is late",
                 "পাইনি", "পৌঁছায়নি", "পৌঁছেনি", "ডেলিভারি হয়নি", "ডেলিভারি পাইনি"],
    "faulty": ["not working", "doesn't work", "does not work", "stopped working", "is broken", "arrived broken", "damaged",
               "defective", "faulty", "wrong item", "wrong product", "missing item", "item is missing",
               "কাজ করছে না", "কাজ করে না", "নষ্ট", "ভাঙা", "ভুল পণ্য", "ভুল প্রোডাক্ট"],
    "problem": ["problem with my", "issue with my", "problem with the order", "i have a problem", "having a problem",
                "having an issue", "সমস্যা হচ্ছে", "সমস্যায় পড়েছি", "আমার সমস্যা"],
}
_COMPILED = {kind: [normalise(p) for p in phrases] for kind, phrases in _PHRASES.items()}


def detect_problem(text: str) -> str | None:
    """The kind of problem the message reports, or None. Fixed phrase rules (English and Bangla), no model."""
    intents = classify_intents(text)
    if "refund" in intents:
        return "refund"
    tokens = normalise(text)
    for kind in KINDS:
        if kind == "complaint" and "complaint" in intents:
            return kind
        if any(_run_match(tokens, phrase) for phrase in _COMPILED.get(kind, ())):
            return kind
    return None


def task_text(kind: str, request_number, channel: str, question: str) -> tuple[str, str, str]:
    """``(title, description, priority)``. The customer's words are quoted as unchecked."""
    title, priority = KINDS[kind]
    where = f"request {request_number}" if request_number else "a conversation"
    words = " ".join(str(question or "").split())[:EXCERPT_CHARS]
    description = (f"Reported in {where} ({channel}). Open the Inbox to reply.\n"
                   f"What the customer wrote (not checked):\n{words}")
    return f"{title}: {where}", description, priority


def open_task(company: str, conversation: str, message: str, kind: str, question: str) -> str | None:
    """A CRM Task (or a ToDo when there is no lead) through the existing channel service. One per kind and conversation a
    day, and at most a few per conversation, so a repeated message cannot flood the team. Returns the task's name."""
    import frappe
    from frappe.utils import add_to_date, now_datetime

    from reckon_sales_agent.conversations import service
    from reckon_sales_agent.providers.channels import create_task
    from reckon_sales_agent.usage import get_settings

    conv = service.own(company, "Sales Conversation", conversation, ["prospect", "display_id", "last_channel"])
    prospect = conv.get("prospect")
    if not prospect or not frappe.db.get_value("Sales Prospect", {"name": prospect, "company": company}, "name"):
        return None
    earlier = frappe.get_all("Conv Audit Event", filters={"company": company, "conversation": conversation, "event": EVENT,
                                                          "creation": [">=", add_to_date(now_datetime(), days=-1)]},
                             pluck="detail_json", limit=MAX_PER_CONVERSATION_DAY)
    if len(earlier) >= MAX_PER_CONVERSATION_DAY or any(f'"kind": "{kind}"' in (d or "") for d in earlier):
        return None
    title, description, priority = task_text(kind, conv.get("display_id"), conv.get("last_channel") or "chat", question)
    task = create_task(prospect, title, description, get_settings(company), priority).provider_message_id
    service.audit(company, conversation, EVENT, "assistant", "Assistant",
                  {"kind": kind, "message": message, "task": task})
    return task


def review(company: str, conversation: str, message: str, question: str, answer: AssistantAnswer) -> AssistantAnswer:
    """The same ``answer`` when the message reports no problem. Otherwise a task is opened and the answer becomes a
    hand-over, so nothing the model wrote is sent. A silent decision (blocked, assistant off) stays silent."""
    try:
        kind = detect_problem(question)
    except Exception:  # noqa: BLE001 - never stops the reply job
        return answer
    if not kind:
        return answer
    outcome, reasons = answer.decision.outcome, answer.decision.reasons
    if outcome == "block" and SILENT_SKIP.intersection(reasons):
        return answer
    recorded = _record(company, conversation, message, kind, question)
    if outcome in ("block", "handoff"):
        return answer
    reason = REASON if recorded else "needs_human"      # never tell the team a task exists when it does not
    return replace(answer, text="", citations=(), decision=SendDecision("handoff", (reason,)), handoff_reason=reason)


def _record(company: str, conversation: str, message: str, kind: str, question: str) -> bool:
    """Open the task in its own savepoint. True when the team has one (new or from earlier today)."""
    import frappe

    try:
        frappe.db.savepoint(EVENT)
        if open_task(company, conversation, message, kind, question):
            return True
        return bool(frappe.db.exists("Conv Audit Event", {"company": company, "conversation": conversation, "event": EVENT}))
    except Exception:  # noqa: BLE001 - a person still takes over; the failure is logged without the message
        try:
            frappe.db.rollback(save_point=EVENT)
        except Exception:  # noqa: BLE001
            pass
        frappe.log_error(title="After-sale task not opened", message=f"conversation {conversation}")
        return False
