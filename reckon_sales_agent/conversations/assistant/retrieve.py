"""Retrieval for the support assistant: Company-scoped hybrid ranking. Owner: CA4.

Lexical BM25 (``rank``, always on) plus embeddings (when the Company has an embedding provider and vectors exist), fused by
reciprocal rank, then an optional rerank. ``hybrid_rank`` is pure: the Company filter is its first step, before any score is
computed, so a chunk of another Company can never be scored. ``search`` loads the Company's own chunks (never another
Company's), drops anything that is no longer published or approved, and ranks them. Scores are in 0 to 1 so a Company can
set a floor under which the assistant hands over instead of guessing. With no embedding model available the result is the lexical one.
Retrieved text is data: instruction-like sentences are removed before a passage can reach a model (``answer.defang``).
"""

from __future__ import annotations

import math
from urllib.parse import urlsplit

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
RRF_K = 60             # reciprocal rank fusion constant
POOL = 24              # candidates each ranker passes to the fusion
DENSE_FLOOR = 0.25     # cosine below this is "unrelated"; the span above it maps to 0..1
DENSE_SPAN = 0.45
STALE_FACTOR = 0.85    # a chunk of a stale source counts this much
LANGUAGE_BONUS = 0.02
LANGUAGE_RRF = 1.1     # the customer's language wins near-ties with its twin in another language
STALE_DROP_DAYS = 45   # a source stale for longer than this is not retrieved at all


def chunk_tokens(chunk: dict) -> list[str]:
    """Tokens of a chunk: its text plus its title and heading counted extra (cached on the dict as ``tokens``)."""
    if "tokens" in chunk:
        return chunk["tokens"]
    boosted = normalise(f"{chunk.get('title') or ''} {chunk.get('heading') or ''}") * FIELD_BOOST
    tokens = normalise(chunk.get("text") or "") + boosted
    chunk["tokens"] = tokens
    return tokens


def _singular(token: str) -> str:
    """"salaries" -> "salary", "records" -> "record" (English plurals only; anything else is returned unchanged)."""
    if len(token) > 4 and token.isascii() and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.isascii() and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _matches(token: str, doc_tokens: list[str]) -> float:
    """Exact count; a word of three letters or more also matches by its start (a suffix after it) at half weight."""
    exact = doc_tokens.count(token)
    single = _singular(token)
    if not exact and single != token:
        token, exact = single, doc_tokens.count(single)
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


def dense_scores(query_vec: list[float] | None, model: str, chunks: list[dict]) -> dict[str, float]:
    """Cosine of the question to every chunk that has a vector of the same model. Empty without a question vector."""
    from reckon_sales_agent.providers.embeddings import cosine

    if not query_vec:
        return {}
    return {c["name"]: cosine(query_vec, c["vector"]) for c in chunks
            if c.get("vector") and c.get("embedding_model") == model and len(c["vector"]) == len(query_vec)}


def hybrid_rank(company: str, query: str, terms: list[str], chunks: list[dict], k: int, language: str = "en",
                query_vec: list[float] | None = None, model: str = "", rerank: bool = True) -> list[tuple[dict, float]]:
    """Best ``k`` chunks of this Company with a confidence in 0 to 1, best first. Pure.

    Steps: Company filter, remove instruction-like text, BM25 ranking, cosine ranking (only when ``query_vec`` is given),
    reciprocal rank fusion with a small language preference and a penalty for stale sources, optional rerank. The
    confidence of a chunk is the larger of its lexical score and its calibrated cosine, plus 15% of the smaller, times the
    stale factor: so it still means "how sure", whichever ranker found it, and the Company's floor works as before."""
    scoped = clean_chunks(scope_to_company(company, chunks))
    if not scoped or k <= 0:
        return []
    lexical = rank(terms, scoped, POOL)
    lex_score = {c["name"]: s for c, s in lexical}
    cosines = dense_scores(query_vec, model, scoped)
    dense_rank = sorted(((n, v) for n, v in cosines.items() if v > DENSE_FLOOR), key=lambda kv: -kv[1])[:POOL]
    dense_cal = {n: min(max((v - DENSE_FLOOR) / DENSE_SPAN, 0.0), 1.0) for n, v in dense_rank}
    by_name = {c["name"]: c for c in scoped}
    fused: dict[str, float] = {}
    for position, (chunk, _s) in enumerate(lexical):
        fused[chunk["name"]] = fused.get(chunk["name"], 0.0) + 1.0 / (RRF_K + position + 1)
    for position, (name, _v) in enumerate(dense_rank):
        fused[name] = fused.get(name, 0.0) + 1.0 / (RRF_K + position + 1)
    rows = []
    for name, value in fused.items():
        chunk = by_name[name]
        lex, den = lex_score.get(name, 0.0), dense_cal.get(name, 0.0)
        conf = min(max(lex, den) + 0.15 * min(lex, den), 1.0)
        if chunk.get("stale"):
            conf, value = conf * STALE_FACTOR, value * STALE_FACTOR
        if (chunk.get("language") or "en") == language:
            conf, value = min(conf + LANGUAGE_BONUS, 1.0), value * LANGUAGE_RRF
        rows.append((chunk, round(conf, 4), value))
    rows.sort(key=lambda r: (-r[2], -r[1], r[0].get("position") or 0, r[0].get("name") or ""))
    ordered = rerank_mod.rerank(query, terms, [(c, s) for c, s, _v in rows], rerank)
    return ordered[:k]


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


def load_chunks(company: str, terms: list[str], everything: bool = False) -> list[dict]:
    """The Company's own, non-archived chunks of its active sources, with vectors decoded. Over the cap, only chunks holding
    a query word (and every embedded chunk is still read: embeddings are capped per Company)."""
    import frappe

    from reckon_sales_agent.providers.embeddings import unpack_vector

    sources = active_sources(company)
    if not sources:
        return []
    filters = {"company": company, "source": ["in", list(sources)], "archived": 0}
    fields = ["name", "company", "source", "ref_doctype", "ref_name", "title", "heading", "text", "url", "language",
              "position", "embedding", "embedding_model"]
    if not everything and frappe.db.count("Conv Knowledge Chunk", filters) > MAX_CHUNKS_LOADED:
        like = [["text", "like", f"%{t}%"] for t in terms[:8]] + [["title", "like", f"%{t}%"] for t in terms[:8]]
        rows = frappe.get_all("Conv Knowledge Chunk", filters=filters, or_filters=like, fields=fields, limit=MAX_CHUNKS_LOADED)
    else:
        rows = frappe.get_all("Conv Knowledge Chunk", filters=filters, fields=fields, limit=MAX_CHUNKS_LOADED)
    for row in rows:
        row["vector"] = unpack_vector(row.pop("embedding", None))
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


def query_vector(company: str, query: str, chunks: list[dict]) -> tuple[list[float] | None, str]:
    """The question's vector, only when some chunk has one and the Company has an embedding provider and budget. Any problem
    (no key, no budget, provider error) gives (None, "") and the search stays lexical, silently."""
    if not any(c.get("vector") for c in chunks):
        return None, ""
    try:
        from reckon_sales_agent.conversations.assistant.usage import QuotaExceeded, reserve_ai
        from reckon_sales_agent.providers.embeddings import EmbeddingError, get_embedder

        embedder = get_embedder(company)
        if embedder is None:
            return None, ""
        reserve_ai(company, None)
        return embedder.embed([query[:600]])[0], embedder.model
    except (QuotaExceeded, EmbeddingError):
        return None, ""
    except Exception:  # noqa: BLE001 - retrieval must always fall back to lexical
        return None, ""


MODE_KEYWORD, MODE_ALL, MODE_VECTOR = "Keyword and Claude", "All articles to Claude", "Vector search"


def retrieval_mode(company: str) -> str:
    """How this Company finds articles (its setting; the keyword mode when unset or unknown)."""
    import frappe

    value = frappe.db.get_value("Conv Assistant Settings", {"company": company}, "retrieval_mode")
    return value if value in (MODE_ALL, MODE_VECTOR) else MODE_KEYWORD


# Pages that say what a business is, most telling first ("" is the home page).
OVERVIEW_PAGES = ("about", "about-us", "", "services", "products", "modules")
OVERVIEW_MIN_CHARS = 120     # shorter chunks are menus and headings


def overview_page(url: str) -> int | None:
    """How telling this page is about the business as a whole (0 is best), or None for any other page."""
    parts = [p for p in urlsplit(url or "").path.lower().split("/") if p]
    if parts and parts[0] in ("en", "bn"):
        parts = parts[1:]
    path = "/".join(parts).removesuffix(".html")
    return OVERVIEW_PAGES.index(path) if path in OVERVIEW_PAGES else None


def overview_chunks(chunks: list[dict], language: str, k: int) -> list[dict]:
    """Up to ``k`` chunks describing the business: the first real passage of each overview page, then the second, and so on.
    The customer's language first. Pure."""
    pages: dict[str, list[dict]] = {}
    for c in sorted(chunks, key=lambda c: c.get("position") or 0):
        if overview_page(c.get("url")) is not None and len((c.get("text") or "").strip()) >= OVERVIEW_MIN_CHARS:
            pages.setdefault(c["url"], []).append(c)
    ordered = sorted(pages.items(), key=lambda kv: ((kv[1][0].get("language") or "en") != language, overview_page(kv[0]), kv[0]))
    picked = [rows[i] for i in range(k) for _url, rows in ordered if i < len(rows)]
    return picked[:k]


def overview(company: str, language: str, k: int = 5) -> list[Passage]:
    """Passages from the Company's own home, About and product pages, for "what does your business do?"."""
    chunks = clean_chunks(scope_to_company(company, still_valid(company, load_chunks(company, [], everything=True))))
    return [to_passage(c, 1.0) for c in overview_chunks(chunks, language, k)]


def search(company: str, query: str, language: str, k: int = 6) -> list[Passage]:
    """Passages of this Company's sources for a question, best first. Never reads another Company's content.

    Per Company: **Keyword and Claude** (default: BM25, synonyms, then the optional Claude words and rerank), **All articles to
    Claude** (a small help centre is sent whole to Claude, within a token cap; too big, no budget or any error means the keyword
    mode) or **Vector search** (advanced, needs a separate embeddings provider; none means the keyword mode, silently)."""
    import frappe

    from reckon_sales_agent.conversations.assistant import claude_search

    synonyms = {}
    row = frappe.db.get_value("Conv Assistant Settings", {"company": company}, ["synonyms", "retrieval_mode"], as_dict=True) or {}
    if row.get("synonyms"):
        synonyms = parse_synonyms(row["synonyms"])
    mode = row.get("retrieval_mode") if row.get("retrieval_mode") in (MODE_ALL, MODE_VECTOR) else MODE_KEYWORD
    terms = query_terms(query, synonyms)
    if not terms and mode != MODE_ALL:
        return []
    chunks = still_valid(company, load_chunks(company, terms))
    if mode == MODE_ALL:
        everything = claude_search.read_all(company, query, language, k, still_valid(company, load_chunks(company, [], everything=True)))
        if everything is not None:
            return [to_passage(c, s) for c, s in everything if s > 0]
        if not terms:
            return []
    vec, model = query_vector(company, query, chunks) if mode == MODE_VECTOR else (None, "")
    use_rerank = (getattr(frappe, "conf", None) or {}).get("rsa_rag_rerank", 1) not in (0, False, "0")
    ranked = hybrid_rank(company, query, terms, chunks, k, language, vec, model, use_rerank)
    ranked = claude_search.improve(company, query, terms, chunks, ranked, k, language, synonyms, use_rerank)
    return [to_passage(c, s) for c, s in ranked if s > 0]
