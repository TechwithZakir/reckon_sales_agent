"""Help search: lexical scoring over title, summary and body, Bangla-aware tokens. Owner: CA4.

Search is lexical (design 9.4, decisions D10 and D12): the database narrows the candidates with a plain ``LIKE`` on the
words, and the ranking is pure Python so it is testable without a database. The public search box stays lexical on purpose:
it is open to anyone and unmetered, so it must never call a paid AI service. The support assistant adds an optional, metered Claude
step (``assistant/claude_search.py``) on top of the same lexical ranking in ``assistant/retrieve.py`` (see ``docs/conversation-agent/rag.md``); both share ``normalise`` and
``query_terms`` here. The ``set_reranker`` hook stays for a metered, signed-in caller. Every function that reads articles takes the Company and refuses a portal that belongs to another Company.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections.abc import Callable

from reckon_sales_agent.conversations.types import SearchHit

CACHE_SECONDS = 60
MAX_QUERY_CHARS = 200
MAX_TERMS = 8
MAX_CANDIDATES = 200
FIELD_WEIGHTS = {"title": 5.0, "summary": 2.5, "body": 1.0}
BENGALI = re.compile(r"[ঀ-৿]")
ZWNJ, ZWJ = "‌", "‍"
BENGALI_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
STOPWORDS = frozenset(
    "a an and are as at be by can do does for from how i if in is it its me my of on or our so that the this to us was "
    "we what when where which who why will with you your long take takes taken please tell need want know about have has "
    "get got could would should much many there been".split()
) | frozenset(
    "এবং ও এর কি কী আমি আমার আমাদের আপনি আপনার এই এটা এটি যে করে হয় হবে না থেকে জন্য কোন কিভাবে কীভাবে কত তো তা "
    "সে তার তাদের কেন কখন কোথায় আছে আছি আর বা".split()
)

_reranker: Callable[[str, list[SearchHit]], list[SearchHit]] | None = None


def set_reranker(fn: Callable[[str, list[SearchHit]], list[SearchHit]] | None) -> None:
    """Optional hook for a metered, signed-in caller (decision D10). None keeps the lexical order."""
    global _reranker
    _reranker = fn


def _keep_joiner(chars: list[str], index: int) -> bool:
    """A zero-width joiner is kept only between two Bengali characters (inside a conjunct), never elsewhere."""
    return (chars[index] == ZWJ and 0 < index < len(chars) - 1 and bool(BENGALI.match(chars[index - 1]))
            and bool(BENGALI.match(chars[index + 1])))


def normalise(text: str) -> list[str]:
    """Tokens of a text: Unicode NFC, case-folded, Bengali digits as ASCII digits, stray joiners removed, split on anything
    that is not a letter, a combining mark or a digit. No stemming."""
    chars = list(unicodedata.normalize("NFC", str(text or "")[:20000]).translate(BENGALI_DIGITS))
    kept = [c for i, c in enumerate(chars) if c not in (ZWNJ, ZWJ) or _keep_joiner(chars, i)]
    folded = "".join(kept).casefold()
    tokens, current = [], []
    for ch in folded:
        category = unicodedata.category(ch)
        if category[0] in "LNM" or ch == ZWJ:
            current.append(ch)
        elif current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))
    return [t for t in tokens if t and not all(c == ZWJ for c in t)]


def query_terms(text: str, synonyms: dict[str, list[str]] | None = None) -> list[str]:
    """Search terms of a question: tokens without stop words and one-letter words, unique, in order, at most 8. A
    Company synonym list may add words (``{"price": ["cost", "fee"]}``)."""
    seen, out = set(), []
    for token in normalise(str(text or "")[:MAX_QUERY_CHARS]):
        if token in STOPWORDS or (len(token) < 2 and not BENGALI.match(token)) or token in seen:
            continue
        seen.add(token)
        out.append(token)
    for token in list(out):
        for extra in (synonyms or {}).get(token, []):
            if extra not in seen:
                seen.add(extra)
                out.append(extra)
    return out[: MAX_TERMS + 4]


def parse_synonyms(text: str | None) -> dict[str, list[str]]:
    """Lines like ``price, cost, fee`` (or ``price = cost = fee``) become a two-way map of single words. Pure."""
    groups = []
    for line in str(text or "").splitlines():
        words = [w for w in (" ".join(normalise(part)) for part in re.split(r"[=,]", line)) if w and " " not in w]
        if len(words) > 1:
            groups.append(words[:8])
    out: dict[str, list[str]] = {}
    for group in groups[:100]:
        for word in group:
            out.setdefault(word, [])
            out[word] += [w for w in group if w != word and w not in out[word]]
    return out


def _tf(token: str, tokens: list[str], prefix: bool) -> float:
    exact = tokens.count(token)
    if exact or not prefix or len(token) < 3:
        return float(exact)
    return 0.5 * sum(1 for t in tokens if t.startswith(token) and len(t) <= len(token) + 6)


def score_with_idf(query_tokens: list[str], doc_tokens: dict[str, list[str]], idf: dict[str, float] | None = None) -> float:
    """Higher is better, 0 means no query word was found. Each query word counts once, in the field where it counts
    most; a word found by its start (a suffix after it) counts half; a title that holds every word in order gets a
    bonus. ``idf`` weights rarer words more (computed by the caller over its candidates)."""
    total = 0.0
    unique = list(dict.fromkeys(query_tokens))
    for token in unique:
        best = 0.0
        for fieldname, weight in FIELD_WEIGHTS.items():
            tf = _tf(token, doc_tokens.get(fieldname, []), prefix=True)
            if tf:
                best = max(best, weight * (tf / (tf + 1.0)) * 2)
        total += best * (idf or {}).get(token, 1.0)
    title = doc_tokens.get("title", [])
    if len(unique) > 1 and title and _contains_run(title, unique):
        total += 3.0
    return round(total, 4)


def score(query_tokens: list[str], doc_tokens: dict[str, list[str]]) -> float:
    """Contract entry: the score of one document for a query (no IDF)."""
    return score_with_idf(query_tokens, doc_tokens, None)


def _contains_run(tokens: list[str], run: list[str]) -> bool:
    for i in range(len(tokens) - len(run) + 1):
        if tokens[i:i + len(run)] == run:
            return True
    return False


def rank_articles(query_tokens: list[str], docs: list[dict], limit: int = 10) -> list[tuple[dict, float]]:
    """Rank candidate dicts that carry ``tokens`` ({title, summary, body}). Pure. Ties go to the lower ``position``
    then the title, so the order is stable."""
    n = max(len(docs), 1)
    idf = {}
    for token in set(query_tokens):
        df = sum(1 for d in docs if any(_tf(token, d["tokens"].get(f, []), True) for f in FIELD_WEIGHTS))
        idf[token] = 0.5 + math.log(1 + (n - df + 0.5) / (df + 0.5)) / 2
    scored = [(d, score_with_idf(query_tokens, d["tokens"], idf)) for d in docs]
    scored = [(d, s) for d, s in scored if s > 0]
    scored.sort(key=lambda item: (-item[1], item[0].get("position") or 0, item[0].get("title") or ""))
    return scored[:limit]


# --------------------------------------------------------------------------- database side

def _portal_company(portal: str) -> str | None:
    import frappe

    return frappe.db.get_value("Help Portal", portal, "company")


def _cache_key(company: str, portal: str, locale: str, terms: list[str], limit: int) -> str:
    digest = hashlib.sha256(json.dumps([company, portal, locale, terms, limit], ensure_ascii=False).encode()).hexdigest()
    return f"rsa_help_search:{digest[:32]}"


def candidates(company: str, portal: str, locale: str, terms: list[str]) -> list[dict]:
    """Published articles of this portal and locale that hold at least one term. Company and portal are both checked."""
    import frappe

    if _portal_company(portal) != company:
        return []
    like = [[field, "like", f"%{term}%"] for term in terms[:MAX_TERMS] for field in ("title", "summary", "body_text")]
    return frappe.get_all(
        "Help Article",
        filters={"company": company, "portal": portal, "locale": locale, "status": "Published"},
        or_filters=like,
        fields=["name", "title", "slug", "summary", "body_text", "position", "category"],
        limit=MAX_CANDIDATES,
    )


def _synonyms_for(company: str) -> dict[str, list[str]]:
    import frappe

    try:
        text = frappe.db.get_value("Conv Assistant Settings", {"company": company}, "synonyms")
    except Exception:
        text = None
    return parse_synonyms(text)


def search(company: str, portal: str, locale: str, query: str, limit: int = 10) -> list[SearchHit]:
    """Top articles for a visitor's words, best first. Empty for an empty query or a portal of another Company."""
    import frappe

    terms = query_terms(query, _synonyms_for(company))[:MAX_TERMS]
    limit = max(1, min(int(limit or 10), 20))
    if not terms:
        return []
    key = _cache_key(company, portal, locale, terms, limit)
    cached = frappe.cache.get_value(key)
    if cached:
        return [SearchHit(**hit) for hit in cached]
    rows = candidates(company, portal, locale, terms)
    docs = [{**r, "tokens": {"title": normalise(r.get("title")), "summary": normalise(r.get("summary")),
                             "body": normalise(r.get("body_text"))}} for r in rows]
    ranked = rank_articles(terms, docs, limit)
    from reckon_sales_agent.conversations.helpcenter.render import snippet

    hits = [SearchHit(article=d["name"], title=d["title"], slug=d["slug"],
                      snippet=snippet(d.get("summary") or d.get("body_text") or "", terms), score=s)
            for d, s in ranked]
    if _reranker is not None:
        hits = _reranker(query, hits)[:limit]
    frappe.cache.set_value(key, [hit.__dict__ for hit in hits], expires_in_sec=CACHE_SECONDS)
    return hits


def record_search_gap(portal: str, query: str) -> None:
    """Remember a search that found nothing (the words only, no IP) so authors can see what is missing. Best effort."""
    import frappe

    words = " ".join(normalise(str(query or "")[:80]))[:80]
    if not words:
        return
    try:
        raw = frappe.db.get_value("Help Portal", portal, "search_gaps_json") or "{}"
        gaps = json.loads(raw) if raw.startswith("{") else {}
        gaps[words] = int(gaps.get(words, 0)) + 1
        if len(gaps) > 200:
            gaps = dict(sorted(gaps.items(), key=lambda kv: -kv[1])[:150])
        frappe.db.set_value("Help Portal", portal, "search_gaps_json", json.dumps(gaps, ensure_ascii=False)[:60000],
                            update_modified=False)
    except Exception:  # noqa: BLE001 - content-gap notes must never break a search
        return


def warm_cache() -> int:
    """Hourly (optional): touches each published portal's article list so the first visitor is not the slow one."""
    import frappe

    count = 0
    for portal in frappe.get_all("Help Portal", filters={"published": 1}, pluck="name", limit=500):
        frappe.get_all("Help Article", filters={"portal": portal, "status": "Published"}, pluck="name", limit=1)
        count += 1
    return count
