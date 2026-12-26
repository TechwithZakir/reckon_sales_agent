"""Send decision for assistant output (facts only) and the sensitive-topic rules. Owner: CA4. Pure.

Approval is a permission boundary, not a confidence score (ADR-007). ``decide_send`` reads only facts. A model's
confidence is never an input: ``retrieval_score`` and ``self_check`` choose between answering and handing over earlier,
in the graph, and can never turn a refusal here into a send.
"""

from __future__ import annotations

from reckon_sales_agent.agents.policy import ALLOW, BLOCKED, decide
from reckon_sales_agent.conversations.assistant.whatsapp import REASONS as WHATSAPP_REASONS
from reckon_sales_agent.conversations.helpcenter.search import normalise
from reckon_sales_agent.conversations.types import SendDecision, SendFacts

HANDOFF_NOW = frozenset({"person", "complaint", "refund", "legal", "health", "personal_data", "angry", "blocked_topic"})
SENSITIVE = HANDOFF_NOW | {"pricing"}

# Plain-language reasons, shown to the team (never to the customer).
REASONS = {
    "person": "The customer asked for a person.",
    "complaint": "The customer sounds unhappy or is making a complaint.",
    "refund": "The customer asks about a refund or getting money back.",
    "legal": "The message touches a legal matter.",
    "health": "The message touches health or safety.",
    "personal_data": "The customer asks about their personal data or account security.",
    "angry": "The customer sounds angry.",
    "blocked_topic": "The message is about a topic your team keeps for people only.",
    "pricing": "The message is about price, discounts or contract terms.",
    "pricing_not_in_articles": "The customer asks about price, and no article states one.",
    "no_knowledge": "Nothing in your articles and documents answers this.",
    "low_score": "Your articles and documents only partly match the question.",
    "verification": "The drafted answer did not pass the safety checks.",
    "quota_exhausted": "The monthly AI limit is used up.",
    "turn_cap": "The assistant already answered as often as your limit allows in this conversation.",
    "model_unsure": "The assistant was not sure its answer is right.",
    "model_failed": "The AI service could not be used just now.",
    "needs_human": "The assistant decided a person should answer.",
    "repeated": "The customer has written several times without getting an answer.",
    "customer_problem": "The customer reports a problem. A task was opened for your team.",
    "data_unverified": "The customer asked about their own records, but who they are has not been verified.",
    "data_empty": "The customer asked about their own records, and none were found.",
    "data_failed": "Looking up the customer's own records did not work just now.",
    "data_rate_limited": "The limit for looking up customer records is used up for now.",
    "data_sensitive": "The answer contains the customer's own money or personal details, so a person approves it first.",
}

REASONS.update(WHATSAPP_REASONS)

# data skill denial codes (data_guard) -> hand-over reason
_DATA_REASONS = {"data_unverified": "data_unverified", "data_no_contact": "data_unverified",
                 "data_cap_conversation": "data_rate_limited", "data_cap_daily": "data_rate_limited",
                 "quota_exhausted": "quota_exhausted"}

# phrase lists: English and Bangla. A phrase is matched as a run of words; a Bangla word also matches when the message word
# continues it (দাম matches দামের).
_PHRASES = {
    "person": ["talk to a person", "talk to a human", "talk to someone", "speak to a person", "speak to a human",
               "speak to someone", "real person", "human agent", "live agent", "customer care", "call me", "agent please",
               "মানুষের সাথে", "মানুষের সঙ্গে", "কারো সাথে কথা", "কারও সাথে কথা", "এজেন্টের সাথে", "প্রতিনিধি", "অফিসারের সাথে",
               "ফোন করুন", "কল করুন"],
    "complaint": ["complaint", "complain", "terrible", "worst", "unacceptable", "disappointed", "cheated", "scam", "fraud",
                  "not happy", "very bad", "bad service", "অভিযোগ", "প্রতারণা", "প্রতারক", "খারাপ সার্ভিস", "বিরক্ত", "ক্ষুব্ধ",
                  "হতাশ"],
    "refund": ["refund", "money back", "chargeback", "return my money", "give my money", "রিফান্ড", "টাকা ফেরত", "ফেরত চাই",
               "টাকা ফেরত"],
    "legal": ["lawyer", "legal", "sue you", "court", "lawsuit", "attorney", "police", "আইনি", "আদালত", "মামলা", "উকিল",
              "আইনজীবী", "থানা"],
    "pricing": ["price", "pricing", "cost", "discount", "quote", "how much", "fee", "any offer", "special offer", "offer price", "best offer", "eid offer", "contract", "quotation",
                "দাম", "মূল্য", "ছাড়", "ডিসকাউন্ট", "চুক্তি", "কত টাকা", "খরচ", "ফি", "অফার"],
    "health": ["medical", "injury", "injured", "allergy", "medicine", "poison", "dangerous", "unsafe", "fire hazard", "chest pain", "bleeding", "symptom",
               "pregnant", "overdose", "emergency", "hospital", "চিকিৎসা", "হাসপাতাল", "জরুরি", "অ্যালার্জি", "বিপজ্জনক", "আহত", "বিষ"],
    "personal_data": ["my data", "delete my data", "personal data", "my account details", "password", "otp", "card number",
                      "nid number", "আমার তথ্য", "পাসওয়ার্ড", "ওটিপি", "কার্ড নম্বর", "এনআইডি"],
    "angry": ["stupid", "idiot", "useless", "rubbish", "bakwas", "nonsense", "বোকা", "বাজে", "অকেজো"],
}
_COMPILED: dict[str, list[list[str]]] = {k: [normalise(p) for p in v] for k, v in _PHRASES.items()}


def _run_match(tokens: list[str], phrase: list[str]) -> bool:
    if not phrase:
        return False
    n = len(phrase)
    for i in range(len(tokens) - n + 1):
        window = tokens[i:i + n]
        # A Bangla word also matches with a suffix (up to 4 letters); an English word of five or more letters matches its
        # plural or past tense (refund, refunds, refunded), so "I want refunds" is caught like "I want a refund".
        if all(w == p or (w.startswith(p) and ((len(p) >= 2 and ord(p[0]) > 0x0980 and len(w) <= len(p) + 4)
                                               or (len(p) >= 5 and p.isascii() and len(w) <= len(p) + 3)))
               for w, p in zip(window, phrase, strict=True)):
            return True
    return False


def parse_blocked_topics(text: str | list[str] | None) -> list[str]:
    """One topic per line or comma, trimmed, at most 100."""
    if isinstance(text, list):
        raw = [str(t) for t in text]
    else:
        raw = [part for line in str(text or "").splitlines() for part in line.split(",")]
    return [t.strip() for t in raw if t.strip()][:100]


def topic_blocked(text: str, blocked_topics: list[str] | str | None) -> bool:
    tokens = normalise(text)
    return any(_run_match(tokens, normalise(topic)) for topic in parse_blocked_topics(blocked_topics))


def classify_intents(text: str, blocked_topics: list[str] | str | None = None) -> set[str]:
    """The sensitive intents found in a message (rules only; a model check may only add to this, never remove)."""
    tokens = normalise(text)
    found = {intent for intent, phrases in _COMPILED.items() if any(_run_match(tokens, p) for p in phrases)}
    raw = str(text or "")
    letters = [c for c in raw if c.isalpha()]
    if raw.count("!") >= 3 or (len(letters) >= 12 and sum(c.isupper() for c in letters) / len(letters) > 0.7):
        found.add("angry")
    if topic_blocked(raw, blocked_topics):
        found.add("blocked_topic")
    return found


def is_sensitive(text: str, blocked_topics: list[str], language: str) -> bool:
    """True when the message needs a person's care: refund, complaint, legal, price, health, personal data, anger, a
    request for a person, or a topic the Company blocked. ``language`` is accepted for the contract; the rules cover both."""
    return bool(classify_intents(text, blocked_topics) & SENSITIVE)


def handoff_intent(intents: set[str]) -> str | None:
    """The first reason that means "hand over now" (before any answer is written), in a fixed order."""
    for code in ("person", "legal", "refund", "complaint", "health", "personal_data", "angry", "blocked_topic"):
        if code in intents:
            return code
    return None


def reason_text(code: str | None) -> str:
    return REASONS.get(code or "", "A person should look at this.")


def data_handoff_reason(status: str, code: str) -> str | None:
    """The hand-over reason for a data lookup that did not give records (None when it did, or none was needed)."""
    if status == "denied":
        return _DATA_REASONS.get(code, "data_failed")
    if status == "failed":
        return _DATA_REASONS.get(code, "data_failed")
    if status == "empty":
        return "data_empty"
    return None


def apply_data_policy(decision: SendDecision, sensitive: bool) -> SendDecision:
    """An answer built on money or personal data is never sent unseen: auto becomes a draft for approval. It can only
    make a decision stricter."""
    if sensitive and decision.outcome == "auto":
        return SendDecision("draft", ("data_sensitive",))
    return decision


def decide_send(facts: SendFacts) -> SendDecision:
    """Auto, draft, hand off or block, from facts only. Every refusal lists its reasons (codes, for the audit row).

    * ``block``: the assistant must stay silent (off, copilot only, human only, kill switch, contact blocked or opted out).
    * ``handoff``: a person must take over (limit used up, blocked topic, safety checks failed, turn cap).
    * ``draft``: an agent approves before anything goes out (default mode, any condition for auto reply missing).
    * ``auto``: only when every condition of design 10.6 holds.
    """
    reasons: list[str] = []
    mode = facts.inbox_mode
    if mode == "Off":
        return SendDecision("block", ("assistant_off",))
    if mode == "Copilot only":
        return SendDecision("block", ("copilot_only",))
    if facts.conversation_ai_mode == "Human only":
        return SendDecision("block", ("human_only",))
    if facts.kill_switch:
        return SendDecision("block", ("kill_switch",))
    if facts.contact_blocked:
        return SendDecision("block", ("contact_blocked",))
    policy = decide("answer_routine_question", {
        "suppressed": facts.suppressed, "consent": False if facts.consent_withdrawn else None,
        "kill_switch": facts.kill_switch, "channel_allows": facts.channel_allows_auto})
    if policy.outcome == BLOCKED:
        return SendDecision("block", ("suppressed_or_no_consent",) if (facts.suppressed or facts.consent_withdrawn)
                            else ("policy_blocked",))
    if not facts.quota_ok:
        return SendDecision("handoff", ("quota_exhausted",))
    if facts.topic_blocked:
        return SendDecision("handoff", ("blocked_topic",))
    if not facts.verified or facts.citations < max(facts.min_citations, 1):
        return SendDecision("handoff", ("verification",))
    if facts.ai_turns_used >= facts.ai_turns_max:
        return SendDecision("handoff", ("turn_cap",))
    # From here a person-visible answer exists; the only question is whether it needs a person's approval first.
    if mode != "Auto reply":
        return SendDecision("draft", ("draft_for_approval",))
    if not facts.auto_reply_enabled:
        reasons.append("auto_reply_not_enabled")
    if facts.sensitive:
        reasons.append("sensitive_topic")
    if policy.outcome != ALLOW:
        reasons.append("channel_not_allowed")
    if not facts.inside_business_hours:      # decision D5: the require_business_hours flag cannot relax this
        reasons.append("outside_business_hours")
    return SendDecision("draft", tuple(reasons)) if reasons else SendDecision("auto", ("all_conditions_met",))
