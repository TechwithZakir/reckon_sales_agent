"""Optional rerank of the best few candidates. Owner: CA4. Pure.

The built-in reranker costs nothing and calls no model: it looks at how completely a passage covers the question (its
words in the title, the heading and the text, a run of the question's words in order, how close they sit). A model-based
reranker can be plugged in with ``set_model_reranker`` (its cost must go through the usage meter in the caller). Reranking
only reorders; it never adds a passage and never raises a score above what the first stage found, so it cannot turn a weak
match into a confident answer.
"""

from __future__ import annotations

from collections.abc import Callable

from reckon_sales_agent.conversations.helpcenter.search import normalise

TOP_N = 12
MAX_SHIFT = 0.05          # the most the heuristic may add to the order key (about five places)

Scored = tuple[dict, float]
ModelReranker = Callable[[str, list[Scored]], list[Scored]]
_model_reranker: ModelReranker | None = None


def set_model_reranker(fn: ModelReranker | None) -> None:
    global _model_reranker
    _model_reranker = fn


def _coverage(terms: list[str], tokens: list[str]) -> float:
    if not terms:
        return 0.0
    present = set(tokens)
    return sum(1 for t in terms if t in present or any(x.startswith(t) for x in present if len(t) >= 3)) / len(terms)


def _run_bonus(terms: list[str], tokens: list[str]) -> float:
    """1 when the question's words appear in the same order in a short stretch of the passage, else a smaller share."""
    if len(terms) < 2 or not tokens:
        return 0.0
    best, window = 0, 12
    positions = [i for i, t in enumerate(tokens) if t in terms]
    for i, start in enumerate(positions):
        seen = {tokens[p] for p in positions[i:] if p - start < window}
        best = max(best, len(seen))
    return min(best / len(set(terms)), 1.0)


def heuristic_key(terms: list[str], chunk: dict) -> float:
    """A small extra for the order, 0 to ``MAX_SHIFT``."""
    head = normalise(f"{chunk.get('title') or ''} {chunk.get('heading') or ''}")
    body = normalise(chunk.get("text") or "")
    shift = 0.5 * _coverage(terms, head + body) + 0.3 * _coverage(terms, head) + 0.2 * _run_bonus(terms, body)
    return round(MAX_SHIFT * shift, 4)


def rerank(query: str, terms: list[str], scored: list[Scored], enabled: bool = True) -> list[Scored]:
    """Reorder the first ``TOP_N`` candidates (the rest keep their place). Scores are unchanged."""
    if not enabled or len(scored) < 2:
        return scored
    head, tail = scored[:TOP_N], scored[TOP_N:]
    if _model_reranker is not None:
        try:
            reordered = _model_reranker(query, head)
            if {c.get("name") for c, _ in reordered} == {c.get("name") for c, _ in head}:
                return reordered + tail
        except Exception:  # noqa: BLE001 - a failing reranker must never break an answer; keep the first-stage order
            pass
    keyed = [(c, s, heuristic_key(terms, c)) for c, s in head]
    # The first-stage position is the main key (index 0 is best): a bigger shift lets a passage overtake near neighbours only.
    ordered = sorted(enumerate(keyed), key=lambda it: (-(len(keyed) - it[0]) * 0.01 - it[1][2] * 1.0, it[0]))
    return [(c, s) for _i, (c, s, _k) in ordered] + tail
