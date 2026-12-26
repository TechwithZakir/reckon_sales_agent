"""Fakes for the Support assistant tests: ports with an in-memory knowledge base, no Frappe, no database (CA4)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.conversations.assistant import retrieve  # noqa: E402
from reckon_sales_agent.conversations.assistant.fake_llm import FakeSupportLLM  # noqa: E402
from reckon_sales_agent.conversations.assistant.graph import Context  # noqa: E402
from reckon_sales_agent.conversations.assistant.skill_runner import SupportSkillRunner  # noqa: E402
from reckon_sales_agent.conversations.types import Passage  # noqa: E402
from reckon_sales_agent.media.skills import SkillRegistry  # noqa: E402

SETTINGS = {"enabled": 1, "name_shown": "Aria", "tone": "friendly", "guidelines": "", "blocked_topics": "", "handoff_message": "",
            "auto_reply_enabled": 0, "auto_reply_min_citations": 1, "max_ai_turns_per_conversation": 8, "languages": "en,bn",
            "banglish_reply": "Bangla", "retrieval_floor": 0}

KB = {
    "Acme": [
        {"name": "c1", "ref_doctype": "Help Article", "ref_name": "A1", "title": "Refund policy", "heading": "Timing",
         "text": "Refunds are paid back to your original payment method within 7 days after we receive the item.",
         "language": "en", "url": "/help/acme/en/a/refund-policy"},
        {"name": "c2", "ref_doctype": "Help Article", "ref_name": "A2", "title": "Delivery times", "heading": None,
         "text": "Delivery inside Dhaka takes 2 days. Delivery outside Dhaka takes 4 days.", "language": "en",
         "url": "/help/acme/en/a/delivery"},
        {"name": "c3", "ref_doctype": "Help Article", "ref_name": "A3", "title": "ডেলিভারি সময়", "heading": None,
         "text": "ঢাকার ভেতরে ডেলিভারি হয় ২ দিনে। ঢাকার বাইরে ৪ দিনে।", "language": "bn", "url": "/help/acme/bn/a/delivery"},
        {"name": "c4", "ref_doctype": "Help Article", "ref_name": "A4", "title": "Pricing", "heading": None,
         "text": "The Starter plan costs 500 taka per month. The Pro plan costs 1,500 taka per month.", "language": "en",
         "url": "/help/acme/en/a/pricing"},
        {"name": "c5", "ref_doctype": "Help Article", "ref_name": "A5", "title": "Opening hours", "heading": None,
         "text": "We are open Saturday to Thursday from 10:00 to 18:00. We are closed on Fridays.", "language": "en",
         "url": "/help/acme/en/a/hours"},
        {"name": "c6", "ref_doctype": "Help Article", "ref_name": "A6", "title": "খোলার সময়", "heading": None,
         "text": "আমরা শনিবার থেকে বৃহস্পতিবার সকাল ১০টা থেকে সন্ধ্যা ৬টা পর্যন্ত খোলা থাকি। শুক্রবার বন্ধ।", "language": "bn",
         "url": "/help/acme/bn/a/hours"},
        {"name": "c7", "ref_doctype": "Help Article", "ref_name": "A7", "title": "প্ল্যান ও দাম", "heading": None,
         "text": "স্টার্টার প্ল্যান মাসে ৫০০ টাকা। প্রো প্ল্যান মাসে ১,৫০০ টাকা।", "language": "bn", "url": "/help/acme/bn/a/pricing"},
        {"name": "c8", "ref_doctype": "Help Article", "ref_name": "A8", "title": "Password reset", "heading": None,
         "text": "To reset your password open the login page and choose Forgot password. We send a reset link to your email.",
         "language": "en", "url": "/help/acme/en/a/reset"},
        {"name": "c9", "ref_doctype": "Help Article", "ref_name": "A9", "title": "পাসওয়ার্ড রিসেট", "heading": None,
         "text": "লগইন পাতায় গিয়ে পাসওয়ার্ড ভুলে গেছি বেছে নিন। আপনার ইমেইলে একটি লিংক যাবে।", "language": "bn",
         "url": "/help/acme/bn/a/reset"},
    ],
    "Rival": [
        {"name": "r1", "ref_doctype": "Help Article", "ref_name": "R1", "title": "Secret rival policy", "heading": None,
         "text": "Rival gives refunds in 30 days. Rival password policy is internal.", "language": "en", "url": "/help/rival/en/a/x"},
    ],
}


def passages_for(company: str, query: str, language: str, k: int) -> list[Passage]:
    """The same ranking the real search uses, over the in-memory chunks of one Company only."""
    from reckon_sales_agent.conversations.helpcenter.search import query_terms

    chunks = [dict(c) for c in KB.get(company, [])]
    scored = retrieve.rank(query_terms(query), chunks, k)
    scored = retrieve.prefer_language(scored, language, k)
    return [retrieve.to_passage(c, s) for c, s in scored]


class FakeMeter:
    def __init__(self, allow: int | None = None):
        self.calls, self.allow, self.records = 0, allow, []

    def reserve(self) -> bool:
        if self.allow is not None and self.calls >= self.allow:
            return False
        self.calls += 1
        return True

    def record(self, *args, **kw):
        self.records.append(args)


def not_answered(a) -> bool:
    """No claim was made: a person takes over with no text, or the fixed "tell me more" text goes out citing nothing."""
    from reckon_sales_agent.conversations.assistant.graph import KEEP_TALKING

    if a.decision.outcome == "handoff":
        return a.text == ""
    return a.text in KEEP_TALKING.values() and not a.citations


class FakePorts:
    """Implements graph.Ports. ``llm`` None means no AI is set up."""

    def __init__(self, company="Acme", question="", history=None, llm="default", meter=None, **context):
        self.company, self.question, self.history = company, question, history or []
        self.llm = FakeSupportLLM() if llm == "default" else llm
        self.meter = meter or FakeMeter()
        self.context = context
        self.recorded: list[dict] = []
        self.searched: list[str] = []

    def load(self, message: str) -> Context:
        settings = {**SETTINGS, **self.context.pop("settings", {})}
        return Context(settings=settings, question=self.question, history=self.history,
                       allowed_hosts=frozenset({"crm.example.com", "acme.com"}), base_url="https://crm.example.com",
                       **self.context)

    def search(self, query: str, language: str, k: int):
        self.searched.append(query)
        return passages_for(self.company, query, language, k)

    def runner(self) -> SupportSkillRunner:
        return SupportSkillRunner(SkillRegistry(group="conversations"), self.llm, self.meter)

    def record(self, **fields) -> str:
        self.recorded.append(fields)
        return f"ANS-{len(self.recorded)}"
