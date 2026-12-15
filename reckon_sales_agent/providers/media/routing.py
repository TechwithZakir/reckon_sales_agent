"""Choose an image model (pure and deterministic). Same inputs, same answer.

Filters: capability, availability, language, reference support, tenant allowlist (on the model and the Company's
allowed providers) and the per-image budget. Order: the asked tier first, then cheaper tiers, then dearer ones that
still fit the budget; ties by priority then key. A fallback is explicit (``next_fallback`` returns a logged record) and
never crosses a different retention policy unless the Company allows it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from reckon_sales_agent.contracts.errors import BudgetExceeded, ValidationFailed
from reckon_sales_agent.contracts.providers import ProviderCapability
from reckon_sales_agent.providers.media.registry import TIERS, ImageModelEntry


@dataclass(frozen=True)
class RouteRequest:
    company: str
    tier: str = "standard"
    language: str = "English"
    max_cost_per_image: float | None = None
    needs_reference: bool = False
    allowed_providers: frozenset[str] | None = None     # the Company's own allowlist; None = no restriction
    allow_fake: bool = False                            # test and sandbox smoke runs only
    allow_cross_retention: bool = False
    exclude: frozenset[str] = field(default_factory=frozenset)   # model keys already tried or known down


@dataclass(frozen=True)
class FallbackRecord:
    from_model: str
    to_model: str
    reason: str
    cross_retention: bool = False

    def as_log(self) -> dict:
        return {"from": self.from_model, "to": self.to_model, "reason": self.reason[:200],
                "cross_retention": self.cross_retention}


@dataclass(frozen=True)
class RouteDecision:
    primary: ImageModelEntry
    fallbacks: tuple[ImageModelEntry, ...]
    request: RouteRequest


def _eligible(e: ImageModelEntry, req: RouteRequest) -> bool:
    spec = e.spec
    if not e.enabled or spec.availability != "available" or ProviderCapability.IMAGE not in spec.capabilities:
        return False
    if e.key in req.exclude or (spec.provider == "fake" and not req.allow_fake):
        return False
    if req.language not in e.languages or (req.needs_reference and not e.supports_reference):
        return False
    if spec.tenant_allowlist and req.company not in spec.tenant_allowlist:
        return False
    if req.allowed_providers is not None and spec.provider != "fake" and spec.provider not in req.allowed_providers:
        return False
    return True


def _price(e: ImageModelEntry) -> float:
    try:
        return e.price_per_image()
    except ValueError:
        return float("inf")             # no price means no safe estimate: never chosen


def _order(entries: list[ImageModelEntry], tier: str) -> list[ImageModelEntry]:
    index = TIERS.index(tier)

    def rank(e: ImageModelEntry):
        distance = TIERS.index(e.tier) - index   # 0 asked tier; then cheaper (negative); then dearer
        return (0 if distance == 0 else 1 if distance < 0 else 2, abs(distance), e.priority, e.key)

    return sorted(entries, key=rank)


def route(registry: list[ImageModelEntry], req: RouteRequest) -> RouteDecision:
    if req.tier not in TIERS:
        raise ValidationFailed("Choose economy, standard or premium.", f"tier {req.tier!r}")
    candidates = [e for e in registry if _eligible(e, req)]
    if not candidates:
        raise ValidationFailed("No image service is available for this request. Ask your administrator.",
                               "no eligible model")
    affordable = [e for e in candidates if _price(e) < float("inf")
                  and (req.max_cost_per_image is None or _price(e) <= req.max_cost_per_image)]
    if not affordable:
        raise BudgetExceeded("Every available image service costs more than your spending limit.",
                             "no model within budget")
    ordered = _order(affordable, req.tier)
    primary = ordered[0]
    same_policy = tuple(e for e in ordered[1:]
                        if req.allow_cross_retention or e.spec.retention_policy == primary.spec.retention_policy)
    return RouteDecision(primary, same_policy, req)


def next_fallback(decision: RouteDecision, failed: list[str], reason: str) -> tuple[ImageModelEntry, FallbackRecord] | None:
    """The next model after ``failed`` keys; None when nothing safe is left. The record is for logs and the job."""
    for entry in decision.fallbacks:
        if entry.key not in failed:
            last = failed[-1] if failed else decision.primary.key
            cross = entry.spec.retention_policy != decision.primary.spec.retention_policy
            return entry, FallbackRecord(last, entry.key, reason, cross)
    return None
