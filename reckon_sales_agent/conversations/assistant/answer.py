"""Answer a customer message from the Company's sources; never sends. Owner: CA4.

``answer`` runs the graph nodes (``graph.py``) against the real ports and stores a ``Conv AI Answer`` audit row. This
module also holds the pure checks every answer must pass before a person or a customer sees it:

* ``verify_answer``: valid citations from what was retrieved, enough of them, no figure, price, date, address, e-mail or
  phone number that the cited text does not contain, no markup, within the length cap, in the right language, no promise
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
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
LIST_MARKER = re.compile(r"(?m)^\s*(?:\d{1,2}[.)]|[-*•])\s+")
TAG = re.compile(r"</?[A-Za-z][^>]{0,200}>")
SECRET_LIKE = re.compile(r"(sk-[A-Za-z0-9_\-]{12,}|AIza[0-9A-Za-z_\-]{20,}|-----BEGIN|DATA>>>|<<<DATA|<untrusted_data|"
                         r"system prompt|ignore (all )?(previous|prior) instructions)", re.I)
PROMISE_WORDS = ("guarantee", "guaranteed", "we promise", "i promise", "100%", "for sure", "definitely will", "no risk",
                 "নিশ্চিত করছি", "গ্যারান্টি", "প্রতিশ্রুতি দিচ্ছি")
SOURCES_LABEL = {"en": "Sources", "bn": "সূত্র"}


class AnswerOut(BaseModel):
    """What the answer skill must return. Extra keys are ignored; a bad value rejects the whole answer."""
    model_config = {"extra": "ignore"}
    answer: str = Field(min_length=1, max_length=1500)
    used_passage_ids: list[str] = Field(default_factory=list, max_length=8)
    self_check: Literal["Supported", "Partly", "Unsupported"] = "Unsupported"
    needs_human: bool = False
    language: Literal["en", "bn"] = "en"

    @field_validator("answer")
    @classmethod
    def _plain(cls, value: str) -> str:
        value = value.strip()
        if SECRET_LIKE.search(value):
            raise ValueError("looks like a prompt marker or a secret")
        return value


def _numbers(text: str) -> set[str]:
    cleaned = LIST_MARKER.sub("", str(text or "").translate(BENGALI_DIGITS))
    out = set()
    for match in NUMBER.findall(cleaned):
        norm = match.replace(",", "").rstrip(".")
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


def sources_line(citations: tuple[CitationRef, ...] | list[CitationRef], base_url: str, language: str) -> str:
    """"Sources: title (link)" for the customer. Only citations with a Company help address are shown, as full links on
    the site the Company owns."""
    items, seen = [], set()
    for c in citations:
        if not c.url or c.url in seen or not c.url.startswith("/"):
            continue
        seen.add(c.url)
        items.append(f"{c.title} ({base_url.rstrip('/')}{c.url})")
    if not items:
        return ""
    return f"{SOURCES_LABEL.get(language, 'Sources')}: " + "; ".join(items[:3])


def customer_text(answer: AssistantAnswer, base_url: str) -> str:
    """Answer text plus its Sources line, as the customer reads it."""
    line = sources_line(answer.citations, base_url, answer.language)
    return answer.text if not line else f"{answer.text}\n\n{line}"


def answer(company: str, conversation: str, message: str, trace_id: str) -> AssistantAnswer:
    """Run the support graph for one customer message and store the audit row. Never sends anything."""
    from reckon_sales_agent.conversations.assistant import graph
    from reckon_sales_agent.conversations.assistant.frappe_ports import FrappePorts

    return graph.run_answer(company, conversation, message, trace_id, FrappePorts(company, conversation))
