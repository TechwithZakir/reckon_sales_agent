"""Automatic replies on WhatsApp (WA4). Owner: CA4. Pure: facts in, a stricter decision out. No Frappe, no AI.

WhatsApp is the most guarded channel. An automatic reply needs every gate of ``policy.decide_send`` (approved sources only,
hand over on the "must hand over" topics and when unsure, opt-outs, budget, turn cap, business hours) and these on top:

1. The owner switched automatic replies on for that WhatsApp inbox (off by default).
2. The 24-hour reply window is open. Outside it the assistant never sends anything by itself, and never a template: the
   conversation goes to a person with an internal note.
3. The first assistant reply to a new contact (nobody has written to them yet) waits for approval, unless the owner chose
   "trust new contacts" for that inbox.
4. Test mode (dry run) keeps every reply as a draft, written but never sent.
5. A small hourly limit per conversation and per Company.

``apply_whatsapp_policy`` can only make a decision stricter; it never turns a draft, hand-over or block into a send.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from reckon_sales_agent.conversations.types import SendDecision

MAX_AUTO_PER_CONVERSATION_PER_HOUR = 30      # a sales chat is many short turns; each answers a customer message
MAX_AUTO_PER_COMPANY_PER_HOUR = 100

# Plain-language reasons for the team (merged into policy.REASONS).
REASONS = {
    "whatsapp_auto_off": "The assistant is not switched on for this WhatsApp inbox, so it stays silent here.",
    "window_closed": "The customer's last message is more than 24 hours old, so WhatsApp does not allow a free reply. "
                     "A person needs to answer, for example with an approved template.",
    "new_contact": "This is the first reply to a new contact, so it waits for your approval.",
    "dry_run": "Test mode is on for this WhatsApp inbox: the reply is written but not sent.",
    "rate_limited": "The assistant has already replied on WhatsApp as often as the hourly limit allows.",
}


@dataclass(frozen=True)
class InboxConfig:
    auto: bool = False            # the owner switched automatic replies on for this inbox
    trust_new: bool = False       # the owner trusts the assistant with a first reply to a new contact
    dry_run: bool = True          # write replies but never send them (the safe start)


@dataclass(frozen=True)
class WhatsAppFacts:
    config: InboxConfig
    is_new_contact: bool          # nobody has sent this contact a message yet
    window_open: bool             # the free-text reply window of this conversation is open
    auto_last_hour_conversation: int = 0
    auto_last_hour_company: int = 0


def parse_config(raw: str | dict | None, inbox: str) -> InboxConfig:
    """The inbox's switches from the stored JSON. Anything missing or broken means everything off."""
    try:
        data = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw if isinstance(raw, dict) else {})
        row = data.get(inbox) if isinstance(data, dict) else None
    except ValueError:
        row = None
    if not isinstance(row, dict):
        return InboxConfig()
    return InboxConfig(auto=bool(row.get("auto")), trust_new=bool(row.get("trust_new")), dry_run=bool(row.get("dry_run", True)))


def dump_config(raw: str | None, inbox: str, config: InboxConfig) -> str:
    """The stored JSON with this inbox's switches replaced."""
    try:
        data = json.loads(raw) if raw and raw.strip() else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    data[inbox] = {"auto": int(config.auto), "trust_new": int(config.trust_new), "dry_run": int(config.dry_run)}
    return json.dumps(data, sort_keys=True)


def apply_whatsapp_policy(decision: SendDecision, facts: WhatsAppFacts) -> SendDecision:
    """Make a WhatsApp decision stricter where the gates above ask for it. Only an ``auto`` decision is ever changed."""
    if decision.outcome == "block":
        return decision
    cfg = facts.config
    if not cfg.auto:      # nothing at all goes to a customer, not even a draft, until the owner switches this inbox on
        return SendDecision("block", ("whatsapp_auto_off",))
    if decision.outcome != "auto":
        return decision
    if not facts.window_open:
        return SendDecision("handoff", ("window_closed",))      # a person answers; never a template sent unseen
    if (facts.auto_last_hour_conversation >= MAX_AUTO_PER_CONVERSATION_PER_HOUR
            or facts.auto_last_hour_company >= MAX_AUTO_PER_COMPANY_PER_HOUR):
        return SendDecision("handoff", ("rate_limited",))
    if cfg.dry_run:
        return SendDecision("draft", ("dry_run",))
    if facts.is_new_contact and not cfg.trust_new:
        return SendDecision("draft", ("new_contact",))
    return decision


def reply_mode(outcome_status: str, decision: SendDecision) -> str:
    """What the audit entry says happened: ``sent``, ``dry_run`` or ``waiting_for_approval``."""
    if outcome_status == "Queued":
        return "sent"
    return "dry_run" if "dry_run" in decision.reasons else "waiting_for_approval"
