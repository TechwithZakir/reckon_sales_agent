"""Waterfall planner: the next enrichment steps for a prospect, cheapest first, within a budget (pure)."""

from __future__ import annotations

from dataclasses import dataclass

CORE_FIELDS = ("website", "phone", "email", "address", "category", "social_links", "decision_maker_name",
               "decision_maker_title")


@dataclass(frozen=True)
class Step:
    key: str
    cost: int
    fills: tuple[str, ...]
    paid: bool = False
    needs_website: bool = True
    provider: str = ""  # provider key for paid steps


# Own-site steps cost research fetches (1 unit each); paid steps cost their provider's units.
FREE_STEPS = (
    Step("own_site_home", 1, ("phone", "email", "social_links", "address")),
    Step("jsonld", 1, ("phone", "email", "address", "category", "social_links", "decision_maker_name",
                       "decision_maker_title")),  # read from a page already fetched: cheap, ordered after home
    Step("contact_page", 2, ("phone", "email", "address")),
    Step("sitemap", 2, ("decision_maker_name", "decision_maker_title", "email")),
)


@dataclass(frozen=True)
class Plan:
    steps: tuple[Step, ...]
    spent: int
    skipped_for_budget: tuple[str, ...]
    still_missing: tuple[str, ...]


def plan_steps(*, present: set[str], done: set[str], budget: int, has_website: bool,
               paid_providers: list[Step] | None = None, wanted: tuple[str, ...] = CORE_FIELDS,
               allow_paid: bool = False) -> Plan:
    """``present`` fields already have a good value, ``done`` are step keys already run, ``budget`` is the
    Company's remaining enrichment units. Free own-site steps come first (cheapest first), then paid ones only if
    ``allow_paid`` and something is still missing. A step is chosen only if it fills something still missing."""
    missing = [f for f in wanted if f not in present]
    chosen: list[Step] = []
    skipped: list[str] = []
    spent = 0
    still = set(missing)
    candidates = sorted(FREE_STEPS, key=lambda s: (s.cost, FREE_STEPS.index(s)))
    if allow_paid:
        candidates += sorted(paid_providers or [], key=lambda s: (s.cost, s.key))
    for step in candidates:
        if step.key in done or not still:
            continue
        if step.needs_website and not has_website and not step.paid:
            continue
        useful = still & set(step.fills)
        if not useful:
            continue
        if spent + step.cost > budget:
            skipped.append(step.key)
            continue
        chosen.append(step)
        spent += step.cost
        if step.paid:
            still -= useful  # a paid answer is assumed to fill what it claims; the next plan re-checks
        # free steps stay "possible": they may not find anything, so later steps remain candidates
    return Plan(tuple(chosen), spent, tuple(skipped), tuple(missing))


def paid_step(provider) -> Step:
    """Wrap a providers.enrichment provider as a planner step."""
    return Step(f"provider:{provider.key}", provider.cost_units, tuple(provider.fields), paid=True,
                needs_website=False, provider=provider.key)
