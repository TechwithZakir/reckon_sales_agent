"""Pure rules of the sales journey: what a customer's message proves, which stage comes next, what the writer is told.

No Frappe imports. Customer text is untrusted: it is only matched against fixed phrase lists and offered meeting times, and
none of it is copied into the history or the next step.
"""

from __future__ import annotations

import re
from datetime import datetime

from reckon_sales_agent.agents.meetings import slot_label
from reckon_sales_agent.conversations.assistant.answer import _times
from reckon_sales_agent.conversations.assistant.policy import _run_match, normalise

# What a message can prove. The order matters for the deal stage: the strongest one decides.
EVIDENCE_PHRASES = {
    "buy": ["we want to buy", "i want to buy", "want to order", "place an order", "confirm the order", "confirm our order",
            "go ahead", "lets proceed", "let us proceed", "ready to buy", "send the invoice", "send me the invoice",
            "kinte chai", "nite chai", "order korte chai", "কিনতে চাই", "নিতে চাই", "অর্ডার করতে চাই", "অর্ডার কনফার্ম"],
    "discount": ["discount", "best price", "reduce the price", "lower price", "negotiate", "ছাড়", "ডিসকাউন্ট", "কম রাখা"],
    "quote": ["quotation", "quote", "proposal", "কোটেশন", "প্রস্তাবনা"],
    "meeting": ["demo", "meeting", "schedule a call", "book a call", "visit our office", "appointment", "call me",
                "ডেমো", "মিটিং", "দেখা করতে"],
    "interest": ["price", "pricing", "cost", "how much", "interested", "package", "plan", "subscription", "need a software",
                 "looking for", "trial", "dam koto", "দাম", "মূল্য", "কত টাকা", "খরচ", "আগ্রহী", "দরকার"],
}
_EVIDENCE = {kind: [normalise(p) for p in phrases] for kind, phrases in EVIDENCE_PHRASES.items()}
# A sentence that says no proves nothing ("we do not want a demo").
_NEGATION = re.compile(r"\b(not|no|never|don'?t|doesn'?t|won'?t|can'?t|cannot|stop|cancel|nai)\b|(?<!\S)(না|নেই|নাই|নয়)(?!\S)", re.I)
_SENTENCE = re.compile(r"(?<=[.!?।])\s+|\n+")
_ACCEPT = re.compile(r"\b(ok|okay|yes|fine|works|suits|book|confirm(?:ed)?|good|see you|thik|hobe)\b|ঠিক|হবে", re.I)
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
           "december")
_DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(m[:3] for m in _MONTHS) + r")[a-z]*"
                   r"|\b(" + "|".join(m[:3] for m in _MONTHS) + r")[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)

# The deal stage each kind of evidence points to (Frappe CRM's standard names). Never Won or Lost.
STAGE_FOR = {"meeting": "Demo/Making", "quote": "Proposal/Quotation", "discount": "Negotiation", "buy": "Ready to Close"}
DEAL_EVIDENCE = ("buy", "discount", "quote", "meeting")
CLOSED_TYPES = ("Won", "Lost")

RULES_LINE = ("Quote only published prices. Never offer or promise a discount, and never say an order is confirmed: "
              "a person in our team decides that.")


def evidence(text: str) -> set[str]:
    """The kinds of buying evidence in the customer's own message."""
    found: set[str] = set()
    for sentence in _SENTENCE.split(str(text or "")):
        if _NEGATION.search(sentence):
            continue
        tokens = normalise(sentence)
        found |= {kind for kind, phrases in _EVIDENCE.items() if any(_run_match(tokens, p) for p in phrases)}
    return found


def pick_slot(text: str, slots: list[datetime]) -> datetime | None:
    """The one offered time the customer clearly accepted, or None (ambiguous, a question, or a refusal)."""
    chosen: set[datetime] = set()
    for sentence in _SENTENCE.split(str(text or "")):
        if _NEGATION.search(sentence) or sentence.rstrip().endswith("?"):
            continue
        times, _rest = _times(sentence)
        if not times:
            continue
        lowered = sentence.lower()
        days = [i for i, name in enumerate(_WEEKDAYS) if re.search(rf"\b{name}\b", lowered)]
        dates = [(int(a or d), [m[:3] for m in _MONTHS].index((b or c).lower()) + 1) for a, b, c, d in _DATE.findall(lowered)]
        if not days and not dates and not _ACCEPT.search(sentence):
            continue
        chosen |= {s for s in slots if s.strftime("%H:%M") in times and (not days or s.weekday() in days)
                   and (not dates or (s.day, s.month) in dates)}
    return chosen.pop() if len(chosen) == 1 else None


def next_stage(found: set[str], current: str, statuses: dict[str, dict]) -> str | None:
    """A stage further on than ``current`` that the evidence supports. ``statuses``: name -> {type, position}.
    A closed deal never moves and no evidence ever leads to Won or Lost."""
    now = statuses.get(current) or {}
    if (now.get("type") or current) in CLOSED_TYPES:
        return None
    for kind in DEAL_EVIDENCE:
        target = STAGE_FOR[kind]
        row = statuses.get(target)
        if kind not in found or not row or (row.get("type") or target) in CLOSED_TYPES:
            continue
        if int(row.get("position") or 0) > int(now.get("position") or 0):
            return target
    return None


def stage_of(deals: list[dict], meetings: list[dict]) -> str:
    """``deals``: {status, type}; ``meetings``: {status}. A won deal makes a customer; open work makes a deal."""
    if any(d.get("type") == "Won" for d in deals):
        return "customer"
    if any(d.get("type") not in CLOSED_TYPES for d in deals):
        return "in_deal"
    if any(m.get("status") in ("Proposed", "Booked", "Held") for m in meetings):
        return "in_deal"
    return "new"


def _on(value) -> str:
    return value.strftime("%d %b %Y").lstrip("0") if isinstance(value, datetime) else str(value or "")[:10]


def summary(*, first_at=None, channels: tuple[str, ...] = (), received: int = 0, lead_since=None,
            deals: list[dict] = (), meetings: list[dict] = ()) -> str:
    """A short history from our own records: dates, channels, stages. No names, contacts, amounts or free text."""
    lines = []
    if received:
        where = f" on {', '.join(channels)}" if channels else ""
        lines.append(f"First wrote to us on {_on(first_at)}{where}; {received} message(s) from them so far.")
    if lead_since:
        lines.append(f"In our CRM since {_on(lead_since)}.")
    won = [d for d in deals if d.get("type") == "Won"]
    if won:
        lines.append(f"Bought from us before: {len(won)} completed deal(s), last on {_on(won[-1].get('at'))}.")
    for deal in [d for d in deals if d.get("type") not in CLOSED_TYPES][-2:]:
        lines.append(f"Open opportunity at stage '{deal.get('status')}' since {_on(deal.get('since'))}.")
    if any(d.get("type") == "Lost" for d in deals):
        lines.append("An earlier opportunity did not go ahead.")
    for meeting in [m for m in meetings if m.get("status") in ("Booked", "Held", "No-show")][-2:]:
        word = {"Booked": "Demo booked for", "Held": "Demo held on", "No-show": "Missed demo on"}[meeting["status"]]
        when = meeting.get("starts_on")
        lines.append(f"{word} {slot_label(when) if isinstance(when, datetime) else _on(when)}.")
    return "\n".join(lines)


_STAGE_STEPS = {
    "Qualification": "Understand what they need and offer a short demo.",
    "Demo/Making": "Agree a time for the demo, or if it has happened, offer to send a quotation.",
    "Proposal/Quotation": "Ask whether the quotation meets their needs and by when they expect to decide.",
    "Negotiation": "Note their remaining questions; a person in our team answers on price and terms.",
    "Ready to Close": "Confirm they want to go ahead and tell them our team will confirm the order.",
}


def next_step(stage: str, deals: list[dict], meetings: list[dict], *, stopped: bool = False) -> str:
    if stopped:
        return "They asked us not to contact them or are blocked: answer only what they ask and do not sell."
    booked = next((m for m in reversed(meetings) if m.get("status") == "Booked" and m.get("starts_on")), None)
    proposed = next((m for m in reversed(meetings) if m.get("status") == "Proposed" and m.get("slots")), None)
    open_deal = next((d for d in reversed(deals) if d.get("type") not in CLOSED_TYPES), None)
    if booked:
        step = f"A demo is booked for {slot_label(booked['starts_on'])}: confirm it and answer their questions."
    elif proposed:
        times = "; ".join(slot_label(s) for s in proposed["slots"])
        step = f"Ask which of these demo times suits them: {times}."
    elif open_deal:
        step = _STAGE_STEPS.get(open_deal.get("status"), "Carry on from where the opportunity stands and agree the next step.")
    elif stage == "customer":
        step = "They are a customer: help with what they ask, and mention other products only if they ask."
    else:
        step = "Learn what they need, their business and how to reach them, then offer a short demo."
    return f"{step} {RULES_LINE}"
