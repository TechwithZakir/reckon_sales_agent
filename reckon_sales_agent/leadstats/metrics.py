"""Pure arithmetic for the Source Analytics tab: rates, cost per lead and the yield-drop rule."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


def rate(part: int | float, whole: int | float) -> float | None:
    """A percentage with one decimal, or None when there is nothing to divide by."""
    if not whole:
        return None
    return round(100.0 * float(part) / float(whole), 1)


def unit_cost(cost: float | None, count: int | float) -> float | None:
    """Cost of one item; None when the cost is unknown or nothing was found (never 0 or a division error)."""
    if cost is None or not count:
        return None
    return round(float(cost) / float(count), 4)


def parse_unit_costs(raw: Mapping | None) -> dict[str, float]:
    """``{"brave": 0.005}`` from site config; ignores anything that is not a non-negative number."""
    out: dict[str, float] = {}
    for family, value in (raw or {}).items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if value >= 0:
            out[str(family)] = float(value)
    return out


def estimated_requests(queries_done: int | None, retries: int | None) -> int:
    """Provider requests a job made: one per finished search plus every retry."""
    return max(int(queries_done or 0), 0) + max(int(retries or 0), 0)


def estimated_cost(requests: int, per_request: float | None) -> float | None:
    if per_request is None:
        return None
    return round(requests * per_request, 4)


@dataclass(frozen=True)
class JobYield:
    """One finished discovery job of one source, oldest first when in a list."""

    queries: int
    results: int  # records the source returned (created + duplicates)


def yield_dropped(history: Iterable[JobYield], *, min_jobs: int = 3, min_baseline: float = 5.0) -> tuple[bool, float]:
    """True when a normally productive source's latest job returned nothing.

    ``history`` is oldest to newest. The baseline is the average results per job over everything before the latest job
    (at most the ten before it). A source with fewer than ``min_jobs`` earlier jobs, or a baseline under
    ``min_baseline``, is never flagged: a small or new source returning nothing is normal. Returns (dropped, baseline).
    """
    jobs = [j for j in history if j.queries > 0]
    if len(jobs) < min_jobs + 1:
        return False, 0.0
    *earlier, latest = jobs
    earlier = earlier[-10:]
    baseline = sum(j.results for j in earlier) / len(earlier)
    return (latest.results == 0 and baseline >= min_baseline), round(baseline, 1)


def zero_yield_queries(rows: Iterable[Mapping]) -> list[Mapping]:
    """Searches that ran and found nothing: candidates to drop from the plan."""
    return [r for r in rows if r.get("status") == "Done" and not (r.get("results") or 0)]
