"""Where a customer stands, shared by the reply writer and the sales and after-sales work. Frozen contract (lead).

The reply writer calls ``context`` before it writes and ``after_reply`` once a reply is stored. Both work for every
channel. Neither may raise: a failure here must never stop a reply.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Stage = Literal["new", "in_deal", "customer"]


@dataclass(frozen=True)
class Journey:
    stage: Stage = "new"
    summary: str = ""       # short history of this person for the writer: facts from our records only, no secrets
    next_step: str = ""     # what the conversation should move towards now


def context(company: str, conversation: str) -> Journey:
    """The person's stage, history and next step, from this Company's records only. A new contact when unsure."""
    try:
        from reckon_sales_agent.conversations.assistant import journey_records as records
        from reckon_sales_agent.conversations.assistant import journey_rules as rules

        found = records.person(company, conversation)
        if not found:
            return Journey()
        prospect, _conv = found
        lead = records.lead_of(company, prospect)
        deals = records.deals_of(company, lead)
        meetings = records.meetings_of(company, prospect["name"])
        stage = rules.stage_of(deals, meetings)
        since = None
        if lead:
            import frappe

            since = frappe.db.get_value("CRM Lead", {"name": lead, "rsa_company": company}, "creation")
        history = rules.summary(**records.messages_of(company, prospect["name"]), lead_since=since, deals=deals,
                                meetings=meetings)
        step = rules.next_step(stage, deals, meetings, stopped=records.stopped(company, prospect))
        return Journey(stage=stage, summary=history, next_step=step)
    except Exception:
        _log_failure("context", conversation)
        return Journey()


def after_reply(company: str, conversation: str, message: str, reply: str) -> None:
    """Queue the work that moves the sale on (lead, deal stage, meeting, follow-up); see ``deal_mover``.

    ``message`` is the customer's Sales Chat Message (when it is not one, the latest incoming message is used). Our own
    ``reply`` is never taken as evidence of anything.
    """
    try:
        import frappe

        from reckon_sales_agent import job_guard

        base = {"company": company, "conversation": conversation, "message_type": "Incoming"}
        incoming = frappe.db.get_value("Sales Chat Message", {**base, "name": message}, "name")
        if not incoming:
            latest = frappe.get_all("Sales Chat Message", filters=base, pluck="name", order_by="creation desc", limit=1)
            incoming = latest[0] if latest else None
        if not incoming:
            return None
        job_guard.enqueue_for_company("reckon_sales_agent.conversations.assistant.deal_mover.move", company, frappe=frappe,
                                      queue="short", job_id=f"journey:{incoming}", deduplicate=True,
                                      enqueue_after_commit=True, conversation=conversation, incoming=incoming)
    except Exception:
        _log_failure("after_reply", conversation)
    return None


def _log_failure(step: str, conversation: str) -> None:
    try:
        import frappe

        frappe.log_error(title=f"Sales journey failed: {step}", message=f"conversation {conversation}")
    except Exception:
        pass
