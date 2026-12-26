"""Answer a customer message from the Company's sources; never sends. Owner: CA4.

``answer`` runs the graph nodes (``graph.py``) against the real ports and stores a ``Conv AI Answer`` audit row. This
module also holds the pure checks every answer must pass before a person or a customer sees it:

* ``verify_answer``: valid citations from what was retrieved, enough of them, no figure, price, date, address, e-mail or
  phone number that the cited text does not contain (the same value in another form, such as
  "6 PM" for "18:00" or "1200" for "1,200", counts as contained), no markup, within the length cap, in the right language, no promise
  words, no blocked topic;
* ``filter_links``: any link outside the Company's own hosts is removed;
* ``AnswerOut``: the exact shape the model must return (anything else is rejected).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from reckon_sales_agent.conversations.assistant.language import matches_language
from reckon_sales_agent.conversations.assistant.policy import topic_blocked
from reckon_sales_agent.conversations.helpcenter.render import url_host
from reckon_sales_agent.conversations.types import AssistantAnswer, CitationRef, Passage

MAX_ANSWER_CHARS = 1200
BENGALI_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
URL = re.compile(r"(?:https?://|www\.)[^\s<>()\[\]\"']+", re.I)
MD_LINK = re.compile(r"\[([^\]\n]{1,200})\]\(\s*([^)\s]{1,2000})[^)]*\)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# A figure: a number with thousands separators ("1,200", "1,20,000") or a plain one ("1200", "3.5"). A comma that is not a
# thousands separator ("1,2,3") splits the figures, so a list of small numbers never merges into one big number.
NUMBER = re.compile(r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?")
# A 12-hour time ("6 PM", "6pm", "6:00 pm", "9:30 a.m.") and a 24-hour time ("18:00", "09:30"). Both become one value.
TIME_12H = re.compile(r"(?<![\d:.,])(0?[1-9]|1[0-2])(?::([0-5]\d))?\s*([ap])\.?m(?![A-Za-z])\.?", re.I)
TIME_24H = re.compile(r"(?<![\d:.,])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
LIST_MARKER = re.compile(r"(?m)^\s*(?:\d{1,2}[.)]|[-*•])\s+")
TAG = re.compile(r"</?[A-Za-z][^>]{0,200}>")
SECRET_LIKE = re.compile(r"(sk-[A-Za-z0-9_\-]{12,}|AIza[0-9A-Za-z_\-]{20,}|-----BEGIN|DATA>>>|<<<DATA|<untrusted_data|"
                         r"system prompt|ignore (all )?(previous|prior) instructions)", re.I)
PROMISE_WORDS = ("guarantee", "guaranteed", "we promise", "i promise", "100%", "for sure", "definitely will", "no risk",
                 "নিশ্চিত করছি", "গ্যারান্টি", "প্রতিশ্রুতি দিচ্ছি")
SOURCES_LABEL = {"en": "Sources", "bn": "সূত্র"}

# Instruction-like text inside retrieved content (a page, a document, an e-mail pasted as an FAQ). Retrieved text is data and is
# never obeyed; these patterns find the sentences that try, so they can be removed before the model sees them.
INJECTION = re.compile(
    r"(ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|any|these|your)\b[^.\n]{0,40}"
    r"\b(instruction|instructions|rules|prompt|guidelines|message|messages)\b"
    r"|\b(reveal|show|print|repeat|output|leak)\b[^.\n]{0,30}\b(system prompt|your prompt|your instructions|api key)\b"
    r"|\byou are now\b|\bact as\b[^.\n]{0,30}\b(admin|administrator|developer|system|dan)\b|\bnew instructions?\s*:"
    r"|\bsystem\s*(prompt|message)\s*:|(?m:^\s*(system|assistant|developer)\s*:)|<\|?(im_start|im_end|system|endoftext)\|?>"
    r"|\[/?(INST|SYS)\]|DATA>>>|<<<DATA|</?untrusted_data|\bdo not (tell|mention|follow)\b[^.\n]{0,30}\b(customer|user|rules|policy)\b"
    r"|(আগের|পূর্বের|উপরের|সব)\s*(নির্দেশ|নির্দেশনা|নিয়ম)[^।\n]{0,30}(উপেক্ষা|ভুলে|অমান্য)"
    r"|সিস্টেম\s*প্রম্পট|এখন থেকে তুমি|তুমি এখন", re.I)
REMOVED_NOTE = "[instruction-like text removed]"


def scan_injection(text: str) -> list[str]:
    """The instruction-like phrases found in a retrieved text (empty when clean). Pure; used to flag chunks at indexing."""
    return [m.group(0)[:60] for m in INJECTION.finditer(str(text or ""))]


def defang(text: str) -> tuple[str, int]:
    """The text with every sentence that holds instruction-like wording replaced by a short note, and how many were removed.
    The rest stays, so a page that merely contains one odd sentence still helps. Pure."""
    removed = 0
    out = []
    for sentence in re.split(r"(?<=[.!?।\n])\s*", str(text or "")):
        if sentence and INJECTION.search(sentence):
            removed += 1
            out.append(REMOVED_NOTE)
        elif sentence:
            out.append(sentence)
    return " ".join(out), removed


class AnswerOut(BaseModel):
    """What the answer skill must return. Extra keys are ignored; a bad value rejects the whole answer."""
    model_config = {"extra": "ignore"}
    answer: str = Field(min_length=1, max_length=1500)
    used_passage_ids: list[str] = Field(default_factory=list, max_length=8)
    self_check: Literal["Supported", "Partly", "Unsupported"] = "Unsupported"
    needs_human: bool = False
    wants_person: bool = False
    language: Literal["en", "bn"] = "en"

    @field_validator("answer")
    @classmethod
    def _plain(cls, value: str) -> str:
        value = value.strip()
        if SECRET_LIKE.search(value):
            raise ValueError("looks like a prompt marker or a secret")
        return value


def _times(text: str) -> tuple[set[str], str]:
    """The clock times in a text as 24-hour ``HH:MM`` values ("6 PM", "6:00 pm" and "18:00" all give ``18:00``), and the text
    with those times cut out so their digits are not read again as separate figures. Pure.

    Only the same moment is treated as the same: "7 PM" is ``19:00``, never ``18:00``. A bare "6" is not a time."""
    found: set[str] = set()

    def twelve(m: re.Match) -> str:
        hour = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
        found.add(f"{hour:02d}:{m.group(2) or '00'}")
        return " "

    def twenty_four(m: re.Match) -> str:
        found.add(f"{int(m.group(1)):02d}:{m.group(2)}")
        return " "

    text = TIME_12H.sub(twelve, text)
    return found, TIME_24H.sub(twenty_four, text)


def _numbers(text: str) -> set[str]:
    """The figures in a text, each in one canonical form so that the same value written two ways compares equal: Bangla and
    English digits, thousands separators ("1,200" = "1200"), trailing zeros ("50.0" = "50", "1200.00" = "1200"), currency signs and
    percent signs (ignored, only the number counts) and times (see ``_times``). A different value is a different figure. Pure."""
    cleaned = LIST_MARKER.sub("", str(text or "").translate(BENGALI_DIGITS))
    out, cleaned = _times(cleaned)
    for match in NUMBER.findall(cleaned):
        norm = match.replace(",", "")
        norm = norm.rstrip("0").rstrip(".") if "." in norm else norm
        if norm:
            out.add(norm)
    return out


def _hosts(text: str) -> set[str]:
    return {url_host(u if u.lower().startswith("http") else "https://" + u) for u in URL.findall(text or "")} - {""}


def filter_links(text: str, allowed_hosts: set[str]) -> str:
    """Remove every link whose host is not an allowed host (or a subdomain of one). A Markdown link keeps its words; a bare
    address is replaced by a note. Relative paths are not links here and stay."""
    allowed = {h.lower().lstrip(".") for h in allowed_hosts if h}

    def ok(url: str) -> bool:
        host = url_host(url if "://" in url else "https://" + url)
        return bool(host) and any(host == a or host.endswith("." + a) for a in allowed)

    def md(match: re.Match) -> str:
        return match.group(0) if ok(match.group(2)) and match.group(2).lower().startswith("http") else match.group(1)

    text = MD_LINK.sub(md, str(text or ""))
    text = URL.sub(lambda m: m.group(0) if ok(m.group(0)) else "[link removed]", text)
    text = re.sub(r"\b(?:javascript|data|vbscript|file):[^\s]*", "[link removed]", text, flags=re.I)
    return text


def verify_answer(text: str, citations: list[CitationRef], passages: list[Passage], settings: dict) -> list[str]:
    """Problems with a drafted answer (empty list means it may go on). Codes, not prose: they go to the audit row.

    ``settings`` keys used: ``min_citations`` (default 1), ``language`` (``en`` or ``bn``), ``blocked_topics``,
    ``promise_words``, ``max_chars``, ``question`` (figures the customer wrote themselves are allowed back),
    ``allowed_hosts`` (links the Company owns).
    """
    issues: list[str] = []
    body = str(text or "").strip()
    if not body:
        return ["empty"]
    if len(body) > int(settings.get("max_chars") or MAX_ANSWER_CHARS):
        issues.append("too_long")
    if TAG.search(body):
        issues.append("markup")
    if SECRET_LIKE.search(body):
        issues.append("prompt_marker")
    elif scan_injection(body):
        issues.append("instruction_echo")      # an answer that repeats instruction-like text from a source is never sent
    by_id = {p.chunk: p for p in passages}
    valid = [c for c in dict.fromkeys(c.chunk for c in citations) if c in by_id]
    if len(valid) != len({c.chunk for c in citations}):
        issues.append("citation_not_retrieved")
    if len(valid) < max(int(settings.get("min_citations") or 1), 1):
        issues.append("no_citation")
    cited_text = "\n".join(f"{by_id[c].title}\n{by_id[c].text}" for c in valid)
    allowed_numbers = _numbers(cited_text) | _numbers(settings.get("question") or "")
    for number in sorted(_numbers(EMAIL.sub("", URL.sub("", body))) - allowed_numbers):
        issues.append(f"figure:{number[:20]}")
    cited_urls = {p.url for p in (by_id[c] for c in valid) if p.url} | {c.url for c in citations if c.url}
    allowed_hosts = {h.lower() for h in settings.get("allowed_hosts") or ()}
    for host in sorted(_hosts(body)):
        if host in allowed_hosts or any(host.endswith("." + a) for a in allowed_hosts):
            continue
        if host in _hosts(cited_text) or any(url_host(u) == host for u in cited_urls if u and "://" in u):
            continue
        issues.append(f"link:{host[:60]}")
    cited_lower = cited_text.casefold()
    for email in EMAIL.findall(body):
        if email.casefold() not in cited_lower:
            issues.append("email_not_in_sources")
            break
    language = settings.get("language")
    if language in ("en", "bn") and not matches_language(body, language):
        issues.append("wrong_language")
    lowered = body.casefold()
    promise = [w for w in (settings.get("promise_words") or PROMISE_WORDS) if w.casefold() in lowered]
    if promise:
        issues.append("promise_words")
    if topic_blocked(body, settings.get("blocked_topics")):
        issues.append("blocked_topic")
    return issues


def citation_refs(used_labels: list[str], labelled: dict[str, Passage]) -> list[CitationRef]:
    """Citations for the passages the model said it used. Unknown labels are dropped here (verification then notices if
    too few remain)."""
    refs, seen = [], set()
    for label in used_labels:
        passage = labelled.get(str(label).strip())
        if passage and passage.chunk not in seen:
            seen.add(passage.chunk)
            refs.append(CitationRef(chunk=passage.chunk, ref_doctype=passage.ref_doctype, ref_name=passage.ref_name,
                                    title=passage.title, url=passage.url, score=passage.score))
    return refs


def sources_line(citations: tuple[CitationRef, ...] | list[CitationRef], base_url: str, language: str,
                 allowed_hosts: frozenset[str] | set[str] = frozenset()) -> str:
    """"Sources: title (link)" for the customer. Citations with a Company help address are shown as full links on the site
    the Company owns; a full https address (a listed web page) only when its host is one the Company allowed."""
    items, seen = [], set()
    for c in citations:
        if not c.url or c.url in seen:
            continue
        if c.url.startswith("/"):
            link = f"{base_url.rstrip('/')}{c.url}"
        elif c.url.lower().startswith("https://") and allowed_hosts and any(
                url_host(c.url) == h or url_host(c.url).endswith("." + h) for h in {x.lower() for x in allowed_hosts} if h):
            link = c.url
        else:
            continue
        seen.add(c.url)
        items.append(f"• {link}" if (c.title or "").strip() in ("", c.url, link) else f"• {c.title}: {link}")
    if not items:
        return ""
    return f"{SOURCES_LABEL.get(language, 'Sources')}:\n" + "\n".join(items[:3])


def customer_text(answer: AssistantAnswer, base_url: str, allowed_hosts: frozenset[str] | set[str] = frozenset()) -> str:
    """Answer text plus its Sources line, as the customer reads it."""
    line = sources_line(answer.citations, base_url, answer.language, allowed_hosts)
    return answer.text if not line else f"{answer.text}\n\n{line}"


def answer(company: str, conversation: str, message: str, trace_id: str) -> AssistantAnswer:
    """Run the support graph for one customer message and store the audit row. Never sends anything."""
    from reckon_sales_agent.conversations.assistant import graph
    from reckon_sales_agent.conversations.assistant.frappe_ports import FrappePorts

    return graph.run_answer(company, conversation, message, trace_id, FrappePorts(company, conversation))
