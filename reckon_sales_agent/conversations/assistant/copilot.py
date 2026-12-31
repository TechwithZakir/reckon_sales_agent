"""Copilot for agents: suggest, summarise, rewrite, translate, label. Never auto-sent. Owner: CA4.

Every call checks the person's right to the conversation (``permissions.assert_can``), that the Company switched the
copilot on, and the support AI limit (the meter reserves before each model call). Results are returned to the screen for the
agent to edit; nothing here writes a message, and summaries are not stored.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations.assistant import answer as answer_mod
from reckon_sales_agent.conversations.assistant.graph import (
    PROFILE_PASSAGES,
    history_block,
    passage_block,
    search_query,
    with_profile,
)
from reckon_sales_agent.conversations.assistant.history import journey_values
from reckon_sales_agent.conversations.assistant.language import bangla_for_number, detect_language
from reckon_sales_agent.conversations.assistant.skill_runner import OFF_NOTE, QUOTA_NOTE
from reckon_sales_agent.conversations.types import UserCtx

LANGUAGE_NAME = {"en": "English", "bn": "Bangla"}
TONES = ("friendly", "formal", "short", "warm")
OFF_TEXT = "The copilot is switched off for your company. Ask an admin to turn it on in Support assistant settings."


class SummaryOut(BaseModel):
    summary: str = Field(min_length=1, max_length=900)


class TextOut(BaseModel):
    text: str = Field(min_length=1, max_length=3000)


class LabelsOut(BaseModel):
    labels: list[str] = Field(default_factory=list, max_length=5)


def _ports(company: str, conversation: str | None):
    from reckon_sales_agent.conversations.assistant.frappe_ports import FrappePorts

    return FrappePorts(company, conversation or "")


def _check(company: str, ctx: UserCtx, conversation: str | None, action: str = "reply") -> dict:
    from reckon_sales_agent.conversations import permissions
    from reckon_sales_agent.conversations.assistant.frappe_ports import settings_dict

    if ctx.company != company:
        raise ValidationFailed("You do not have permission to do this.")
    permissions.assert_can(ctx, action, conversation)
    settings = settings_dict(company)
    if not int(settings.get("copilot_enabled") or 0):
        raise ValidationFailed(OFF_TEXT)
    return settings


def _fail(note: str) -> ValidationFailed:
    if note == QUOTA_NOTE:
        return ValidationFailed("Your company's AI limit for this month is used up. You can write the reply yourself.")
    if note == OFF_NOTE:
        return ValidationFailed("No AI service is set up for your company yet.")
    return ValidationFailed("The assistant could not make a suggestion this time. Please try again or write it yourself.")


def _tone(settings: dict) -> str:
    return str(settings.get("tone") or "friendly and professional")[:80]


def suggest_reply(company: str, ctx: UserCtx, conversation: str, instruction: str | None = None) -> dict:
    """A draft reply with the sources it used. Returned to the agent; never sent."""
    settings = _check(company, ctx, conversation)
    ports = _ports(company, conversation)
    history = ports._history()
    question = next((t for who, t in reversed(history) if who == "Customer"), "")
    if not question:
        raise ValidationFailed("There is no customer message to answer yet.")
    language = detect_language(question)
    reply_language = "bn" if language in ("bn",) or (language == "banglish" and settings.get("banglish_reply") != "English") \
        else "en"
    phone = getattr(ports, "contact_phone", None)
    if callable(phone) and bangla_for_number(settings, phone()):
        reply_language = "bn"
    passages = ports.search(search_query(question, history), reply_language, 6)
    overview, where = getattr(ports, "overview", None), getattr(ports, "journey", None)
    block, labelled = passage_block(with_profile(passages, overview(reply_language, PROFILE_PASSAGES) if callable(overview) else []))
    # Only the next step, not the history: a team member may not be allowed to see this person's other chats.
    next_step = journey_values(where() if callable(where) else None)["next_step"]
    values = {"contact_history": "(nothing known)", "next_step": next_step,
              "company_notes": settings.get("guidelines") or "(none)", "tone": _tone(settings), "language_name": LANGUAGE_NAME[reply_language],
              "instruction": (instruction or "")[:400], "passages": block or "(no passages found)",
              "conversation": history_block(history), "question": question}
    run = ports.runner().run("support-copilot-reply", values,
                             frozenset({"instruction", "company_notes", "contact_history", "next_step", "passages", "conversation", "question"}),
                             answer_mod.AnswerOut, LANGUAGE_NAME[reply_language], 700)
    if run.data is None:
        raise _fail(run.note)
    out = run.data
    from reckon_sales_agent.conversations.assistant.frappe_ports import allowed_hosts

    text = answer_mod.filter_links(out.answer, set(allowed_hosts(company, settings)))
    cites = answer_mod.citation_refs(out.used_passage_ids, labelled)
    return {"text": text, "language": reply_language, "needs_human": bool(out.needs_human or out.self_check == "Unsupported"),
            "citations": [{"title": c.title, "url": c.url, "ref_doctype": c.ref_doctype, "ref_name": c.ref_name}
                          for c in cites], "sent": False}


def summarize(company: str, ctx: UserCtx, conversation: str) -> str:
    settings = _check(company, ctx, conversation, "view")
    ports = _ports(company, conversation)
    history = ports._history()
    if not history:
        raise ValidationFailed("There is nothing to summarise yet.")
    language = "bn" if detect_language(" ".join(t for _w, t in history)) == "bn" else "en"
    run = ports.runner().run("support-summary", {"conversation": history_block(history),
                                                  "language_name": LANGUAGE_NAME[language]},
                             frozenset({"conversation"}), SummaryOut, LANGUAGE_NAME[language], 500)
    if run.data is None:
        raise _fail(run.note)
    del settings
    return run.data.summary


def rewrite(company: str, ctx: UserCtx, text: str, tone: str) -> str:
    settings = _check(company, ctx, None)
    text = (text or "").strip()
    if not text:
        raise ValidationFailed("Write something first.")
    language = "bn" if detect_language(text) == "bn" else "en"
    run = _ports(company, None).runner().run(
        "support-rewrite", {"text": text[:3000], "tone": (tone if tone in TONES else _tone(settings)),
                            "language_name": LANGUAGE_NAME[language]}, frozenset({"text"}), TextOut,
        LANGUAGE_NAME[language], 900)
    if run.data is None:
        raise _fail(run.note)
    return run.data.text


def translate(company: str, ctx: UserCtx, text: str, to: Literal["en", "bn"]) -> str:
    _check(company, ctx, None)
    if to not in LANGUAGE_NAME:
        raise ValidationFailed("Choose English or Bangla.")
    text = (text or "").strip()
    if not text:
        raise ValidationFailed("Write something first.")
    run = _ports(company, None).runner().run("support-translate", {"text": text[:3000], "target_language": LANGUAGE_NAME[to]},
                                             frozenset({"text"}), TextOut, LANGUAGE_NAME[to], 900)
    if run.data is None:
        raise _fail(run.note)
    return run.data.text


def suggest_labels(company: str, ctx: UserCtx, conversation: str) -> list[str]:
    """Labels from the Company's own list that fit the conversation (never new ones)."""
    import frappe

    _check(company, ctx, conversation, "label")
    ports = _ports(company, conversation)
    history = ports._history()
    known = frappe.get_all("Conv Label", filters={"company": company}, pluck="title", limit=100)
    if not history or not known:
        return []
    run = ports.runner().run("support-labels", {"conversation": history_block(history), "labels": ", ".join(known)},
                             frozenset({"conversation"}), LabelsOut, "English", 200)
    if run.data is None:
        raise _fail(run.note)
    allowed = {k.lower(): k for k in known}
    return [allowed[x.lower()] for x in run.data.labels if x.lower() in allowed][:5]
