"""Bounded search planning (pure: no Frappe imports)."""

from __future__ import annotations

from dataclasses import dataclass

from reckon_sales_agent.discovery.gazetteer import (
    PROVIDER_RESULT_CAP,
    expand_with_origin,
    sub_areas,
)

MAX_QUERIES = 50
MAX_PER_QUERY = PROVIDER_RESULT_CAP  # one search never returns more than this
MIN_PER_QUERY = 5  # smaller searches across more keyword x location pairs find more distinct businesses


@dataclass(frozen=True)
class PlannedQuery:
    keyword: str
    location: str
    query_text: str
    max_results: int
    split_from: str = ""  # the broader place this search's area was split out of, when it was


def split_lines(value: str | None) -> list[str]:
    seen: list[str] = []
    for line in (value or "").replace(",\n", "\n").splitlines():
        item = " ".join(line.split()).strip()
        if item and item.lower() not in {s.lower() for s in seen}:
            seen.append(item)
    return seen


def pairs(terms: list[str], places: list[str]) -> list[tuple[str, str]]:
    """Every keyword x location pair, ordered so consecutive searches differ in both."""
    places = places or [""]
    return [(term, places[(i + shift) % len(places)]) for shift in range(len(places)) for i, term in enumerate(terms)]


def spread_plan(terms: list[str], places: list[str], target_count: int, per_query_limit: int,
                max_results_per_job: int, start: int = 0) -> tuple[list[PlannedQuery], int]:
    """Spread one run's leads over many keyword x location pairs; returns the plan and the next start.

    The run asks for at least ``MIN_PER_QUERY`` results per search, so a 20-lead
    run covers four pairs rather than one. Scheduled runs continue from
    ``start``, so over time every pair gets searched. Bounded: at most
    ``MAX_QUERIES`` searches, each within ``per_query_limit``, and the total
    within both the target and the Company's per-job maximum.

    When the keyword x location pairs cannot supply the target because one search stops at
    ``MAX_PER_QUERY`` results, broad places are split into their parts (a district into its
    areas) so the plan has enough distinct searches. Territory data: ``discovery/gazetteer.py``.
    """
    if not terms:
        return [], 0
    budget = max(0, min(int(target_count or 0), int(max_results_per_job or 0)))
    origins: dict[str, str] = {}
    places = list(places or [])
    if budget > len(terms) * max(len(places), 1) * MAX_PER_QUERY and places:
        wanted = -(-budget // MAX_PER_QUERY)  # searches needed at the provider's cap
        expanded = expand_with_origin(places, -(-wanted // len(terms)))
        origins = {label: origin for label, origin in expanded if label != origin}
        places = [label for label, _origin in expanded]
    combos = pairs(terms, places)
    if budget <= 0:
        return [], start % len(combos)
    cap = max(1, min(int(per_query_limit or 1), MAX_PER_QUERY))
    size = min(cap, max(MIN_PER_QUERY, -(-budget // len(combos))))
    count = min(len(combos), MAX_QUERIES, -(-budget // size))
    plan: list[PlannedQuery] = []
    for k in range(count):
        if budget <= 0:
            break
        term, place = combos[(start + k) % len(combos)]
        n = min(size, budget)
        plan.append(PlannedQuery(term, place, f"{term} in {place}" if place else term, n,
                                 origins.get(place, "")))
        budget -= n
    return plan, (start + len(plan)) % len(combos)


def saturation_followups(keyword: str, location: str, found: int, *, max_results: int = MAX_PER_QUERY,
                         cap: int = MAX_PER_QUERY, limit: int = 10) -> list[PlannedQuery]:
    """Smaller-area searches to add when one search returned ``cap`` results (it was cut off).

    Returns nothing when the search came back under the cap or its place cannot be split.
    The caller keeps the result bounded (it adds these to the plan, not to the run's budget).
    """
    if int(found or 0) < cap:
        return []
    size = max(1, min(int(max_results or cap), MAX_PER_QUERY))
    return [PlannedQuery(keyword, area, f"{keyword} in {area}", size, location)
            for area in sub_areas(location, limit)]


def plan_queries(
    industries: str | None,
    keywords: str | None,
    locations: str | None,
    target_count: int,
    per_query_limit: int,
    max_results_per_job: int,
    start: int = 0,
) -> list[PlannedQuery]:
    """Cross keywords (or industries) with locations, capped in count and volume (see ``spread_plan``)."""
    terms = split_lines(keywords) or split_lines(industries)
    if not terms:
        return []
    return spread_plan(terms, split_lines(locations), target_count, per_query_limit, max_results_per_job, start)[0]
