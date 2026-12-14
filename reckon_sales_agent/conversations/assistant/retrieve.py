"""Retrieval for the support assistant: Company-scoped lexical ranking (BM25). Owner: CA4.

V1 is lexical (design 10.4, decision D10): no embeddings vendor. ``rank`` is pure; ``search`` loads the Company's own
chunks (never another Company's), drops anything that is no longer published or approved, and ranks them. Scores are in
0 to 1 so a Company can set a floor under which the assistant hands over instead of guessing.
"""

from __future__ import annotations

import math

from reckon_sales_agent.conversations.helpcenter.search import (
    normalise,
    parse_synonyms,
    query_terms,
)
from reckon_sales_agent.conversations.types import Passage

K1 = 1.5
B = 0.75
DEFAULT_FLOOR = 0.35
MAX_CHUNKS_LOADED = 6000
FIELD_BOOST = 2        # words in the title and heading count this many times


def chunk_tokens(chunk: dict) -> list[str]:
    """Tokens of a chunk: its text plus its title and heading counted extra (cached on the dict as ``tokens``)."""
    if "tokens" in chunk:
        return chunk["tokens"]
    boosted = normalise(f"{chunk.get('title') or ''} {chunk.get('heading') or ''}") * FIELD_BOOST
    tokens = normalise(chunk.get("text") or "") + boosted
    chunk["tokens"] = tokens
    return tokens


def _matches(token: str, doc_tokens: list[str]) -> float:
    """Exact count; a word of three letters or more also matches by its start (a suffix after it) at half weight."""
    exact = doc_tokens.count(token)
    if exact or len(token) < 3:
        return float(exact)
    return 0.5 * sum(1 for t in doc_tokens if t.startswith(token) and len(t) <= len(token) + 5)


def rank(query_tokens: list[str], chunks: list[dict], k: int) -> list[tuple[dict, float]]:
    """Best ``k`` chunks with a score in 0 to 1 (BM25 divided by the best a chunk could get from these words and capped
    at 1). Chunks with no query word score 0 and are left out. Pure; the order is stable (score, then position)."""
    terms = list(dict.fromkeys(t for t in query_tokens if t))
    if not terms or not chunks or k <= 0:
        return []
    docs = [(c, chunk_tokens(c)) for c in chunks]
    n = len(docs)
    avg = (sum(len(t) for _c, t in docs) / n) or 1.0
    df = {t: sum(1 for _c, toks in docs if _matches(t, toks)) for t in terms}
    idf = {t: math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) for t in terms}
    # A question word that no passage has counts three quarters against the score (filler words must not sink a good match, but a
    # question that matches only one of its words must not look sure either).
    denominator = sum(idf[t] if df[t] else 0.75 * idf[t] for t in terms) or 1.0
    scored = []
    for chunk, toks in docs:
        norm = K1 * (1 - B + B * len(toks) / avg)
        total = 0.0
        for t in terms:
            tf = _matches(t, toks)
            if tf:
                total += idf[t] * (tf * (K1 + 1)) / (tf + norm)
        if total > 0:
            scored.append((chunk, round(min(total / denominator, 1.0), 4)))
    scored.sort(key=lambda item: (-item[1], item[0].get("position") or 0, item[0].get("name") or ""))
    return scored[:k]


def to_passage(chunk: dict, score: float) -> Passage:
    return Passage(chunk=chunk["name"], ref_doctype=chunk.get("ref_doctype") or "", ref_name=chunk.get("ref_name") or "",
                   title=chunk.get("title") or "", heading=chunk.get("heading") or None, text=chunk.get("text") or "",
                   url=chunk.get("url"), score=score, language=chunk.get("language") or "en")


def prefer_language(scored: list[tuple[dict, float]], language: str, k: int) -> list[tuple[dict, float]]:
    """Cite articles in the customer's language when there is one: chunks in that language win a small tie-break."""
    boosted = [(c, s + (0.02 if (c.get("language") or "en") == language else 0.0)) for c, s in scored]
    boosted.sort(key=lambda item: (-item[1], item[0].get("position") or 0))
    return [(c, min(s, 1.0)) for c, s in boosted[:k]]


# --------------------------------------------------------------------------- database side

def active_sources(company: str) -> list[str]:
    import frappe

    return frappe.get_all("Conv Knowledge Source", filters={"company": company, "status": "Active"}, pluck="name",
                          limit=500)


def load_chunks(company: str, terms: list[str]) -> list[dict]:
    """The Company's own, non-archived chunks of its active sources. Over the cap, only chunks holding a query word."""
    import frappe

    sources = active_sources(company)
    if not sources:
        return []
    filters = {"company": company, "source": ["in", sources], "archived": 0}
    fields = ["name", "ref_doctype", "ref_name", "title", "heading", "text", "url", "language", "position"]
    if frappe.db.count("Conv Knowledge Chunk", filters) > MAX_CHUNKS_LOADED:
        like = [["text", "like", f"%{t}%"] for t in terms[:8]] + [["title", "like", f"%{t}%"] for t in terms[:8]]
        return frappe.get_all("Conv Knowledge Chunk", filters=filters, or_filters=like, fields=fields,
                              limit=MAX_CHUNKS_LOADED)
    return frappe.get_all("Conv Knowledge Chunk", filters=filters, fields=fields, limit=MAX_CHUNKS_LOADED)


def still_valid(company: str, chunks: list[dict]) -> list[dict]:
    """Drop chunks whose article is no longer published or whose knowledge item is no longer approved, even if the index
    has not caught up yet (unapproved content is never retrievable)."""
    import frappe

    keep = []
    articles = {c["ref_name"] for c in chunks if c["ref_doctype"] == "Help Article"}
    items = {c["ref_name"] for c in chunks if c["ref_doctype"] == "Sales Knowledge Item"}
    live_articles = set(frappe.get_all("Help Article", filters={"company": company, "status": "Published",
                                                                "name": ["in", list(articles)]},
                                       pluck="name")) if articles else set()
    live_items = set(frappe.get_all("Sales Knowledge Item", filters={"company": company, "status": "Approved",
                                                                     "name": ["in", list(items)]},
                                    pluck="name")) if items else set()
    for c in chunks:
        if c["ref_doctype"] == "Help Article" and c["ref_name"] not in live_articles:
            continue
        if c["ref_doctype"] == "Sales Knowledge Item" and c["ref_name"] not in live_items:
            continue
        keep.append(c)
    return keep


def search(company: str, query: str, language: str, k: int = 6) -> list[Passage]:
    """Passages of this Company's sources for a question, best first. Never reads another Company's content."""
    import frappe

    synonyms = {}
    settings = frappe.db.get_value("Conv Assistant Settings", {"company": company}, "synonyms")
    if settings:
        synonyms = parse_synonyms(settings)
    terms = query_terms(query, synonyms)
    if not terms:
        return []
    chunks = still_valid(company, load_chunks(company, terms))
    ranked = prefer_language(rank(terms, chunks, max(k * 3, k)), language, k)
    return [to_passage(c, s) for c, s in ranked if s > 0]
