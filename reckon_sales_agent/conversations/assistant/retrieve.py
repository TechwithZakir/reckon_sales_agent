"""Retrieval for the support assistant: Company-scoped lexical ranking with an optional Claude step. Owner: CA4.

Anthropic is the only AI provider, so there is no vector search. ``rank`` is BM25 over Bangla and English tokens (always on, free),
``rank_for_company`` adds the Company filter (its first step, before any score is computed, so a chunk of another Company can
never be scored), the language and stale adjustments and a free built-in rerank. ``search`` loads the Company's own chunks, drops
anything no longer published or approved, ranks them, and only when the lexical result is weak or ambiguous asks Claude
(``claude_search``: widen the question into search terms, rerank the top candidates), each call metered and any failure ignored.
Scores are in 0 to 1 so a Company can set a floor under which the assistant hands over instead of guessing.
Retrieved text is data: instruction-like sentences are removed before a passage can reach a model (``answer.defang``).
"""

from __future__ import annotations

import math

from reckon_sales_agent.conversations.assistant import rerank as rerank_mod
from reckon_sales_agent.conversations.assistant.answer import REMOVED_NOTE, defang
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
POOL = 24              # candidates kept from the ranking
STALE_FACTOR = 0.85    # a chunk of a stale source counts this much
LANGUAGE_BONUS = 0.02
STALE_DROP_DAYS = 45   # a source stale for longer than this is not retrieved at all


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


def scope_to_company(company: str, chunks: list[dict]) -> list[dict]:
    """The chunks that belong to ``company``. Every chunk must carry its Company; one without, or another's, is dropped. This is
    the first step of ``hybrid_rank``, before anything is scored."""
    return [c for c in chunks if company and c.get("company") == company]


def clean_chunks(chunks: list[dict]) -> list[dict]:
    """Copies of the chunks with instruction-like sentences removed; a chunk that is nothing but such text is dropped."""
    out = []
    for chunk in chunks:
        text, removed = defang(chunk.get("text") or "")
        if removed:
            if len(text.replace(REMOVED_NOTE, "").strip()) < 20:
                continue
            chunk = {**chunk, "text": text}
            chunk.pop("tokens", None)
        out.append(chunk)
    return out


def rank_for_company(company: str, query: str, terms: list[str], chunks: list[dict], k: int, language: str = "en",
                     rerank: bool = True) -> list[tuple[dict, float]]:
    """Best ``k`` chunks of this Company with a confidence in 0 to 1, best first. Pure; no model is called.

    Steps: Company filter, remove instruction-like text, BM25 ranking, a small preference for the customer's language and a
    penalty for stale sources, then the free built-in rerank. The confidence is the BM25 score, so the Company's floor means
    "how well the words match"."""
    scoped = clean_chunks(scope_to_company(company, chunks))
    if not scoped or k <= 0:
        return []
    rows = []
    for chunk, conf in rank(terms, scoped, POOL):
        if chunk.get("stale"):
            conf *= STALE_FACTOR
        same = (chunk.get("language") or "en") == language
        if same:
            conf = min(conf + LANGUAGE_BONUS, 1.0)
        rows.append((chunk, round(conf, 4), same))
    # the customer's language wins ties even when both scores are capped at 1
    rows.sort(key=lambda r: (-r[1], not r[2], r[0].get("position") or 0, r[0].get("name") or ""))
    rows = [(c, s) for c, s, _same in rows]
    return rerank_mod.rerank(query, terms, rows, rerank)[:k]


# --------------------------------------------------------------------------- database side

def active_sources(company: str) -> dict[str, bool]:
    """The Company's usable sources (name to stale). A source that has been stale for too long is left out."""
    import frappe

    rows = frappe.get_all("Conv Knowledge Source", filters={"company": company, "status": "Active"},
                          fields=["name", "stale", "stale_since"], limit=500)
    out = {}
    for r in rows:
        if r.get("stale") and r.get("stale_since"):
            from frappe.utils import add_days, get_datetime, now_datetime

            if get_datetime(r["stale_since"]) < get_datetime(add_days(now_datetime(), -STALE_DROP_DAYS)):
                continue
        out[r["name"]] = bool(r.get("stale"))
    return out


def load_chunks(company: str, terms: list[str]) -> list[dict]:
    """The Company's own, non-archived chunks of its active sources, Over the cap, only chunks holding
    a query word are read."""
    import frappe

    sources = active_sources(company)
    if not sources:
        return []
    filters = {"company": company, "source": ["in", list(sources)], "archived": 0}
    fields = ["name", "company", "source", "ref_doctype", "ref_name", "title", "heading", "text", "url", "language",
              "position"]
    if frappe.db.count("Conv Knowledge Chunk", filters) > MAX_CHUNKS_LOADED:
        like = [["text", "like", f"%{t}%"] for t in terms[:8]] + [["title", "like", f"%{t}%"] for t in terms[:8]]
        rows = frappe.get_all("Conv Knowledge Chunk", filters=filters, or_filters=like, fields=fields, limit=MAX_CHUNKS_LOADED)
    else:
        rows = frappe.get_all("Conv Knowledge Chunk", filters=filters, fields=fields, limit=MAX_CHUNKS_LOADED)
    for row in rows:
        row["stale"] = sources.get(row["source"], False)
    return rows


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

    from reckon_sales_agent.conversations.assistant import claude_search

    synonyms = {}
    settings = frappe.db.get_value("Conv Assistant Settings", {"company": company}, "synonyms")
    if settings:
        synonyms = parse_synonyms(settings)
    terms = query_terms(query, synonyms)
    if not terms:
        return []
    chunks = still_valid(company, load_chunks(company, terms))
    use_rerank = (getattr(frappe, "conf", None) or {}).get("rsa_rag_rerank", 1) not in (0, False, "0")
    ranked = rank_for_company(company, query, terms, chunks, k, language, use_rerank)
    ranked = claude_search.improve(company, query, terms, chunks, ranked, k, language, synonyms, use_rerank)
    return [to_passage(c, s) for c, s in ranked if s > 0]
