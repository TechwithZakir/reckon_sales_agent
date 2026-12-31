"""Graph-shaped nodes for the single-turn support answer (decision D9: a light job, the same contract). Owner: CA4.

    load_context -> guard -> retrieve -> generate -> verify -> decide -> act (record)

Each node is a small function over one state object, so every step is tested without a database or a model. Any node can
end the run with a hand-over (``handoff``); nothing here sends a message. The ports (Company data, search, the AI call,
the audit row) are passed in: real ones in ``frappe_ports.py``, fakes in the tests. The model is reached only through the
skill runner, behind the usage meter, and only ever sees quoted data.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Protocol

from reckon_sales_agent.conversations.assistant import data_registry, data_skills
from reckon_sales_agent.conversations.assistant.answer import (
    AnswerOut,
    citation_refs,
    filter_links,
    verify_answer,
)
from reckon_sales_agent.conversations.assistant.history import clip, journey_values
from reckon_sales_agent.conversations.assistant.language import (
    detect_language,
    is_bangladeshi_number,
    parse_languages,
    reply_language,
    with_greeting,
)
from reckon_sales_agent.conversations.assistant.policy import (
    apply_data_policy,
    classify_intents,
    data_handoff_reason,
    decide_send,
    handoff_intent,
    reason_text,
)
from reckon_sales_agent.conversations.assistant.retrieve import DEFAULT_FLOOR
from reckon_sales_agent.conversations.assistant.skill_runner import (
    QUOTA_NOTE,
    SupportSkillRunner,
    neutralise,
)
from reckon_sales_agent.conversations.assistant.whatsapp import WhatsAppFacts, apply_whatsapp_policy
from reckon_sales_agent.conversations.helpcenter.search import query_terms
from reckon_sales_agent.conversations.types import AssistantAnswer, Passage, SendDecision, SendFacts

MAX_PASSAGES = 8
PASSAGE_CHARS = 1200
PASSAGES_TOTAL_CHARS = 8000
PROFILE_PASSAGES = 2      # who the business is, sent with every ordinary question
HISTORY_TURNS = 16
HISTORY_CHARS = 500
FOLLOW_UP_TERMS = 4      # a message with fewer search words than this may be a follow-up ("yes", "and the second one?")
LANGUAGE_NAME = {"en": "English", "bn": "Bangla"}
PROMISE_AND_FIGURE_NOTE = "The answer was checked against the cited text."


@dataclass
class Context:
    """Facts about one conversation, read on the server. Never contains tokens or other Companies' data."""
    settings: dict
    inbox_mode: str = "Draft for approval"
    conversation_ai_mode: str = "Company default"
    channel: str = "Website"
    channel_allows_auto: bool = True
    inside_business_hours: bool = True
    require_business_hours: bool = True
    kill_switch: bool = False
    contact_blocked: bool = False
    suppressed: bool = False
    consent_withdrawn: bool = False
    question: str = ""
    history: list[tuple[str, str]] = field(default_factory=list)      # ("Customer" | "Agent" | "Assistant", text)
    ai_turns_used: int = 0
    unanswered: int = 0
    allowed_hosts: frozenset[str] = frozenset()
    base_url: str = ""
    whatsapp: WhatsAppFacts | None = None      # only on a WhatsApp inbox: the extra gates of conversations/assistant/whatsapp.py
    phone: str = ""                  # the contact's number, when the channel has one
    new_chat: bool = False           # nothing has been sent to them in this conversation for a day


class Ports(Protocol):
    def load(self, message: str) -> Context: ...

    def search(self, query: str, language: str, k: int) -> list[Passage]: ...

    def runner(self) -> SupportSkillRunner: ...

    def record(self, **fields) -> str: ...

    # Optional: ``journey()`` returns where the person stands (``journey.Journey``), given to the writer as data.
    # Optional: a port that offers ``data()`` (a ``data_skills.DataBackend``) enables the data skills; one without it does not.


@dataclass
class State:
    company: str
    conversation: str
    message: str
    trace_id: str
    ctx: Context | None = None
    language: str = "en"                  # the customer's language: en, bn or banglish
    reply_language: str = "en"
    intents: set[str] = field(default_factory=set)
    passages: list[Passage] = field(default_factory=list)
    retrieval_score: float = 0.0
    draft: str = ""
    self_check: str = ""
    citations: tuple = ()
    issues: list[str] = field(default_factory=list)
    decision: SendDecision | None = None
    handoff_reason: str | None = None
    skill_pin: str = ""
    data: data_skills.DataOutcome | None = None
    data_passages: list[Passage] = field(default_factory=list)
    calls: int = 0
    chars_in: int = 0
    chars_out: int = 0
    done: bool = False
    fallback: str | None = None           # why the sources could not answer; the fixed "tell me more" text goes out instead


# --------------------------------------------------------------------------- helpers (pure)

NO_TURN_LIMIT = 10**9


def passage_block(passages: list[Passage]) -> tuple[str, dict[str, Passage]]:
    """The numbered passages the model sees and the label-to-passage map used to read its answer back."""
    lines, labelled, total = [], {}, 0
    for passage in passages[:MAX_PASSAGES]:
        label = f"P{len(labelled) + 1}"
        title = passage.title + (f" › {passage.heading}" if passage.heading else "")
        text = " ".join(passage.text.split())[:PASSAGE_CHARS]
        line = f"[{label}] {neutralise(title, 120)} — {neutralise(text, PASSAGE_CHARS)}"
        if total + len(line) > PASSAGES_TOTAL_CHARS and labelled:
            break
        total += len(line)
        labelled[label] = passage
        lines.append(line)
    return "\n".join(lines), labelled


def history_block(history: list[tuple[str, str]]) -> str:
    rows = [f"{who}: {' '.join(text.split())[:HISTORY_CHARS]}" for who, text in history[-HISTORY_TURNS:]]
    return "\n".join(clip(rows)) or "(no earlier messages)"


def search_query(question: str, history: list[tuple[str, str]]) -> str:
    """The words to search: the question; a very short one borrows the customer's previous message."""
    if len(query_terms(question)) >= 2:
        return question
    previous = next((t for who, t in reversed(history) if who == "Customer" and t.strip() != question.strip()), "")
    return f"{previous} {question}".strip()


def follow_up_query(question: str, history: list[tuple[str, str]]) -> str:
    """For a short follow-up: the last thing we said plus the question, or "" when there is nothing to borrow."""
    if len(query_terms(question)) >= FOLLOW_UP_TERMS:
        return ""
    last = next((t for who, t in reversed(history) if who != "Customer" and not t.endswith(tuple(KEEP_TALKING.values()))), "")
    return f"{' '.join(last.split())[:300]} {question}" if last else ""


def small_talk(question: str) -> str | None:
    """"greeting" or "thanks" when the whole message is only that; anything more is a real question."""
    words = " ".join(w for w in SMALL_TALK_STRIP.sub(" ", question.casefold()).split() if w not in ADDRESS)
    greetings = SMALL_TALK_WORDS["greeting"]
    if words in PRESENCE or any(words.startswith(g + " ") and words[len(g) + 1:] in PRESENCE for g in greetings):
        return "greeting"
    return next((kind for kind, phrases in SMALL_TALK_WORDS.items() if words in phrases), None)


# "Tell me about your business" names nothing to search for: "business" matches whatever page repeats the word.
ABOUT_BUSINESS = re.compile(
    r"\babout (?:your|the|ur) (?:business|company|organi[sz]ation|firm)\b"
    r"|\babout (?:you|yourself|yourselves|u)\W*$"
    r"|\bwhat (?:do|does) (?:you|u|your company) (?:people |guys )?(?:actually )?do\W*$"
    r"|\bwhat (?:is|'s) your (?:business|company)\b"
    r"|\bwhat (?:kind|type|sort) of (?:business|company)\b"
    r"|\bwho are (?:you|u)\W*$"
    r"|\bcompany profile\b"
    r"|আপনাদের (?:ব্যবসা|কোম্পানি|কম্পানি|প্রতিষ্ঠান)"
    r"|আপনারা (?:কী|কি) (?:কাজ )?করেন")


def asks_about_business(question: str, company: str = "") -> bool:
    """True when the customer asks what this business is, not about one product or price."""
    words = " ".join(question.casefold().split())
    name = company.casefold().split()
    if name and re.search(rf"\babout {re.escape(name[0])}(?: {re.escape(' '.join(name[1:]))})?\W*$" if name[1:]
                          else rf"\babout {re.escape(name[0])}\W*$", words):
        return True
    return bool(ABOUT_BUSINESS.search(words))


def data_sensitive(state: State) -> bool:
    """The answer rests on money or personal data and the Company has not allowed it to skip approval. A Company can allow it
    per skill (``Conv Data Skill.auto_send``, default off); every other condition for an automatic reply still applies."""
    return bool(state.data and state.data.passage is not None and state.data.sensitive and not state.data.auto_send)


def turn_cap(settings: dict) -> int:
    """Most answers in one conversation. 0 means no limit; unset means the default of 8."""
    value = settings.get("max_ai_turns_per_conversation")
    if value is None or value == "":
        return 8
    return int(value) or NO_TURN_LIMIT


MONEY = re.compile(r"(?:৳|\$|€|£|\b(?:BDT|USD|Tk)\b\.?)\s?\d")
PRICE_SEARCH = "plan price per month per year"      # words that price tables use, whatever the customer called it
PRICE_CANDIDATES = 40


def with_prices(passages: list[Passage], ports: Ports, question: str, language: str) -> list[Passage]:
    """For a price question whose best passages state no amount: put the passages that do in front. A page often calls it
    "Pricing" and writes the figures far from the word "price". Passages whose amount comes early (a plan's headline) first."""
    if any(MONEY.search(p.text) for p in passages):
        return passages
    found = ports.search(f"{question} {PRICE_SEARCH}", language, PRICE_CANDIDATES)
    priced = sorted(((MONEY.search(p.text), p) for p in found), key=lambda x: x[0].start() if x[0] else len(x[1].text))
    priced = [p for m, p in priced if m][:MAX_PASSAGES]
    return (priced + [p for p in passages if p.chunk not in {x.chunk for x in priced}])[:MAX_PASSAGES]


def with_profile(found: list[Passage], profile: list[Passage]) -> list[Passage]:
    """The search results with the business's own description after them, so a general question ("how would AI help us?")
    can be answered and tied to what the business offers. Never more than ``MAX_PASSAGES``."""
    extra = [p for p in profile if p.chunk not in {x.chunk for x in found}]
    return found[:MAX_PASSAGES - len(extra)] + extra


def has_price(passages: list[Passage]) -> bool:
    return any(any(ch.isdigit() for ch in p.text) for p in passages)


# Said when the sources cannot answer. Fixed words, so it states no fact that could be wrong.
KEEP_TALKING = {
    "en": "I don't have that detail to hand. Could you tell me a bit more about what you would like to know? "
          "If you would rather talk to a person, just say so.",
    "bn": "এই বিষয়ে বিস্তারিত তথ্য আমার কাছে এখন নেই। আপনি ঠিক কী জানতে চান, একটু বিস্তারিত বলবেন? "
          "কোনো মানুষের সাথে কথা বলতে চাইলে জানাবেন।",
}


SMALL_TALK_STRIP = re.compile(r"[!.,?।🙂🙏👍😊]+")
SMALL_TALK_WORDS = {
    "greeting": {"hi", "hello", "hey", "hi there", "hello there", "good morning", "good afternoon", "good evening",
                 "salam", "assalamu alaikum", "হাই", "হ্যালো", "সালাম", "আসসালামু আলাইকুম"},
    "thanks": {"thanks", "thank you", "thank you so much", "many thanks", "thanks a lot", "ok thanks", "okay thank you",
               "ধন্যবাদ", "অনেক ধন্যবাদ"},
}
# "Is anyone there?" is a greeting too. So is either one followed by a polite form of address.
PRESENCE = {"anyone there", "is anyone there", "anybody there", "is anybody there", "any one there", "are you there",
            "you there", "are you available", "কেউ আছেন", "কেউ আছেন কি", "আছেন"}
ADDRESS = {"sir", "madam", "maam", "team", "bhai", "vai", "ভাই", "স্যার"}
SMALL_TALK = {
    "greeting": {"en": "Hello! How can I help you today?", "bn": "হ্যালো! আজ আপনাকে কীভাবে সাহায্য করতে পারি?"},
    "thanks": {"en": "You're welcome! Is there anything else I can help with?",
               "bn": "আপনাকে স্বাগতম! আর কোনো বিষয়ে সাহায্য করতে পারি?"},
}


# --------------------------------------------------------------------------- nodes

def end(state: State, outcome: str, reason: str | None) -> State:
    state.decision = SendDecision(outcome, (reason,) if reason else ())  # type: ignore[arg-type]
    state.handoff_reason = reason if outcome == "handoff" else None
    state.done = True
    return state


def keep_talking(state: State, why: str) -> State:
    """The assistant does not give up on a question it cannot answer: it asks for more and offers a person. It hands over
    only when the customer asks (or for the sensitive topics in ``guard``). A price question, or one about the customer's
    own records, still goes to a person."""
    if "pricing" in state.intents or state.data_passages:
        return end(state, "handoff", why)
    state.fallback = why
    kind = small_talk(state.ctx.question) if state.ctx else None
    words = SMALL_TALK[kind] if kind else KEEP_TALKING
    state.draft = words.get(state.reply_language, words["en"])
    state.self_check, state.citations, state.issues = "Supported", (), []
    return state


def load_context(state: State, ports: Ports) -> State:
    state.ctx = ports.load(state.message)
    state.language = detect_language(state.ctx.question)
    s = state.ctx.settings
    state.reply_language = reply_language(state.language, parse_languages(s.get("languages")),
                                          s.get("banglish_reply") or "Bangla")
    if (s.get("bangla_for_bd_numbers") and is_bangladeshi_number(state.ctx.phone)
            and "bn" in parse_languages(s.get("languages"))):
        state.reply_language = "bn"
    return state


def guard(state: State) -> State:
    """Stop before any search or model call: silent modes, the kill switch, sensitive topics, caps."""
    c, s = state.ctx, state.ctx.settings
    if c.kill_switch:
        return end(state, "block", "kill_switch")
    if not s.get("enabled"):
        return end(state, "block", "assistant_off")
    if c.inbox_mode in ("Off", "Copilot only"):
        return end(state, "block", "assistant_off" if c.inbox_mode == "Off" else "copilot_only")
    if c.conversation_ai_mode == "Human only":
        return end(state, "block", "human_only")
    if c.contact_blocked or c.suppressed or c.consent_withdrawn:
        return end(state, "block", "contact_blocked" if c.contact_blocked else "suppressed_or_no_consent")
    if c.whatsapp is not None and not c.whatsapp.config.auto:
        return end(state, "block", "whatsapp_auto_off")      # the owner has not switched this WhatsApp inbox on: no reply, no draft
    state.intents = classify_intents(c.question, s.get("blocked_topics"))
    reason = handoff_intent(state.intents)
    if reason:
        return end(state, "handoff", reason)
    if c.ai_turns_used >= turn_cap(s):
        return end(state, "handoff", "turn_cap")
    return state


def data_step(state: State, ports: Ports) -> State:
    """Look up the contact's own records when the message asks for them (data skills; read-only, verified contact only).
    A denied, failed or empty lookup hands over in plain words; a good one becomes the first passage, cited as data."""
    factory = getattr(ports, "data", None)
    backend = factory() if callable(factory) else None
    if backend is None:
        return state
    c = state.ctx
    out = data_skills.lookup(backend, ports.runner(), c.question, c.history, state.reply_language, c.kill_switch)
    state.data = out
    state.calls += out.calls
    state.chars_in += out.chars_in
    state.chars_out += out.chars_out
    reason = data_handoff_reason(out.status, out.reason)
    if reason:
        return end(state, "handoff", reason)
    if out.passage is not None:
        state.data_passages = [out.passage]
    return state


def retrieve(state: State, ports: Ports) -> State:
    c, s = state.ctx, state.ctx.settings
    wanted = state.reply_language
    if small_talk(c.question) and not state.data_passages:
        # Nothing to look up. Searching "hello" finds unrelated pages and the model would then talk about them.
        return keep_talking(state, "small_talk")
    overview = getattr(ports, "overview", None)
    if callable(overview) and not state.data_passages and "pricing" not in state.intents \
            and asks_about_business(c.question, state.company):
        state.passages = overview(wanted, MAX_PASSAGES)      # the home and About pages, not a word search
        if state.passages:
            state.retrieval_score = 1.0
            return state
    state.passages = ports.search(search_query(c.question, c.history), wanted, MAX_PASSAGES)
    state.retrieval_score = state.passages[0].score if state.passages else 0.0
    floor = float(s.get("retrieval_floor") or DEFAULT_FLOOR)
    follow = follow_up_query(c.question, c.history)
    if follow and state.retrieval_score < floor and not state.data_passages:
        found = ports.search(follow, wanted, MAX_PASSAGES)
        if found and found[0].score >= floor:
            state.passages, state.retrieval_score = found, found[0].score
            state.intents |= classify_intents(follow, None) & {"pricing"}      # a "yes" to a price stays a price question
    if "pricing" in state.intents and not state.data_passages and state.passages:
        state.passages = with_prices(state.passages, ports, c.question, wanted)
        state.retrieval_score = max(p.score for p in state.passages)
    if callable(overview) and not state.data_passages and "pricing" not in state.intents:
        state.passages = with_profile(state.passages, overview(wanted, PROFILE_PASSAGES))
    if state.data_passages:       # the customer's own records come first; help passages are kept only when they match well
        state.passages = state.data_passages + [p for p in state.passages if p.score >= floor][:MAX_PASSAGES - 1]
        state.retrieval_score = 1.0
        if "pricing" in state.intents and not has_price(state.passages):
            return end(state, "handoff", "pricing_not_in_articles")
        return state
    if not state.passages:
        return keep_talking(state, "no_knowledge")
    if state.retrieval_score < floor and "pricing" in state.intents:
        return keep_talking(state, "low_score")
    # A weak match ("I'm interested in your product") still goes to the model: its answer must cite a passage and pass
    # the same checks, so the fixed words are only used when that fails.
    if "pricing" in state.intents and not has_price(state.passages):
        return end(state, "handoff", "pricing_not_in_articles")
    return state


def generate(state: State, ports: Ports) -> State:
    c, s = state.ctx, state.ctx.settings
    runner = ports.runner()
    block, labelled = passage_block(state.passages)
    values = {"assistant_name": s.get("name_shown") or "Assistant", "tone": s.get("tone") or "friendly and professional",
              "language_name": LANGUAGE_NAME[state.reply_language], "company_notes": s.get("guidelines") or "(none)",
              "passages": block, "conversation": history_block(c.history), "question": c.question}
    where = getattr(ports, "journey", None)
    values.update(journey_values(where() if callable(where) else None))
    run = runner.run(data_skills.ANSWER_SKILL if state.data_passages else "support-answer", values, frozenset({"company_notes", "passages", "contact_history", "next_step", "conversation", "question"}),
                     AnswerOut, LANGUAGE_NAME[state.reply_language], 1000)
    state.skill_pin, state.calls = run.skill_pin, state.calls + run.calls
    state.chars_in += sum(len(v) for v in values.values()) * max(run.calls, 1)
    if run.data is None:
        return end(state, "handoff", "quota_exhausted" if run.note == QUOTA_NOTE else "model_failed")
    out: AnswerOut = run.data
    state.chars_out += len(out.answer)
    state.draft, state.self_check = out.answer, out.self_check
    state.citations = tuple(citation_refs(out.used_passage_ids, labelled))
    if out.wants_person:
        return end(state, "handoff", "person")
    if out.needs_human:
        return keep_talking(state, "needs_human")
    if out.self_check == "Unsupported":
        return keep_talking(state, "model_unsure")
    return state


def verify(state: State) -> State:
    """Links outside the Company are removed, then the answer must pass every check or a person takes over."""
    c, s = state.ctx, state.ctx.settings
    state.draft = filter_links(state.draft, set(c.allowed_hosts))
    state.issues = verify_answer(state.draft, list(state.citations), state.passages, {
        "min_citations": s.get("auto_reply_min_citations") or 1, "language": state.reply_language,
        "blocked_topics": s.get("blocked_topics"), "question": c.question, "allowed_hosts": set(c.allowed_hosts)})
    if state.data_passages and state.data_passages[0].chunk not in {x.chunk for x in state.citations}:
        state.issues.append("data_not_cited")      # an answer built on the customer's records must cite them
    if state.issues:
        return keep_talking(state, "verification")
    if state.data_passages:
        spec = data_registry.get(state.data.skill) if state.data else None
        notes = data_skills.CATALOGUE_NOTE if spec and spec.owner == "company" else data_skills.SOURCE_NOTE
        state.draft = f"{state.draft.rstrip()}\n\n{notes.get(state.reply_language, notes['en'])}"
    return state


def decide(state: State) -> State:
    c, s = state.ctx, state.ctx.settings
    facts = SendFacts(
        company=state.company, inbox_mode=c.inbox_mode, conversation_ai_mode=c.conversation_ai_mode,  # type: ignore[arg-type]
        auto_reply_enabled=bool(s.get("auto_reply_enabled")), inside_business_hours=c.inside_business_hours,
        require_business_hours=c.require_business_hours, kill_switch=c.kill_switch, contact_blocked=c.contact_blocked,
        suppressed=c.suppressed, consent_withdrawn=c.consent_withdrawn, channel_allows_auto=c.channel_allows_auto,
        topic_blocked="blocked_topic" in state.intents, sensitive=bool(state.intents & {"pricing"}) or data_sensitive(state), verified=not state.issues,
        citations=len(state.citations) if not state.fallback else max(int(s.get("auto_reply_min_citations") or 1), 1),
        min_citations=int(s.get("auto_reply_min_citations") or 1),
        ai_turns_used=c.ai_turns_used, ai_turns_max=turn_cap(s), quota_ok=True)
    decision = apply_data_policy(decide_send(facts), data_sensitive(state))
    if c.whatsapp is not None:
        decision = apply_whatsapp_policy(decision, c.whatsapp)
    if decision.outcome == "auto" and state.self_check != "Supported":
        decision = SendDecision("draft", ("model_partly_sure",))      # the model's doubt can only make this stricter
    state.draft = with_greeting(state.draft, s, state.reply_language, c.new_chat, c.question)
    state.decision = decision
    state.handoff_reason = decision.reasons[0] if decision.outcome == "handoff" else None
    return state


def record(state: State, ports: Ports) -> str:
    """The audit row: one per assistant output, with the decision and the reasons."""
    d = state.decision
    mode = {"auto": "Auto", "draft": "Draft"}.get(d.outcome, "Draft")
    shown = {"auto": "Sent", "draft": "Drafted", "handoff": "Handed off", "block": "Blocked"}[d.outcome]
    return ports.record(
        mode=mode, question_text=state.ctx.question[:2000], answer_text=state.draft if d.outcome in ("auto", "draft") else "",
        citations_json=json.dumps([{"chunk": c.chunk, "ref_doctype": c.ref_doctype, "ref_name": c.ref_name,
                                    "score": c.score} for c in state.citations]),
        retrieval_score=state.retrieval_score, model_self_check=state.self_check or None, decision=shown,
        decision_reason=(", ".join(d.reasons) + (f"; kept talking:{state.fallback}" if state.fallback else "") + ("; " + ",".join(state.issues) if state.issues else "")
                         + (f"; data:{state.data.skill}:{state.data.status}" if state.data and state.data.skill else ""))[:140],
        tokens_in=state.chars_in // 4, tokens_out=state.chars_out // 4, trace_id=state.trace_id,
        language=state.reply_language, handoff_reason=state.handoff_reason, skill_pin=state.skill_pin,
        verification_issues=",".join(state.issues)[:500])


def run_answer(company: str, conversation: str, message: str, trace_id: str, ports: Ports) -> AssistantAnswer:
    """Run every node in order for one customer message. Never sends. Returns the answer with its decision."""
    state = State(company, conversation, message, trace_id)
    load_context(state, ports)
    for step in (guard, lambda s: data_step(s, ports), lambda s: retrieve(s, ports), lambda s: generate(s, ports), verify):
        if state.done or state.fallback:
            break
        step(state)
    if not state.done:
        decide(state)
    silent = state.decision.outcome == "block" and state.decision.reasons[0] in ("assistant_off", "copilot_only", "human_only", "whatsapp_auto_off")
    answer_id = "" if silent else record(state, ports)
    body = state.draft if state.decision.outcome in ("auto", "draft") else ""
    return AssistantAnswer(answer_id=answer_id, text=body, citations=state.citations if body else (), decision=state.decision,
                           language=state.reply_language, handoff_reason=state.handoff_reason)


__all__ = ["Context", "Ports", "State", "reason_text", "run_answer"]
