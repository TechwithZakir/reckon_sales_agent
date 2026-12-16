"""Choose the best value per field (pure).

Score of one observation = base confidence (its own, else the source default) x staleness decay.
Observations that agree (same normalised value) corroborate: each extra independent source type raises the
confidence (noisy-or). A rival value lowers the winner's confidence by the rival's share and is kept as runner-up.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from urllib.parse import urlsplit

from reckon_sales_agent.discovery.normalize import (
    normalize_domain,
    normalize_email,
    normalize_phone,
    normalize_space,
)
from reckon_sales_agent.enrichment.contract import (
    HALF_LIFE_DAYS,
    SOURCE_RANK,
    SOURCE_RELIABILITY,
    FieldValue,
    utcnow,
)

VERIFIED_BONUS = 1.15
FAILED_FACTOR = 0.3
CONFLICT_PENALTY = 0.5  # share of the rival's score taken off the winner
MIN_DECAY = 0.2


def canonical(field_name: str, value: str) -> str:
    """Comparison key: two spellings of the same thing share one key."""
    text = normalize_space(value)
    if field_name == "email":
        mail = normalize_email(text)
        local, at, domain = mail.rpartition("@")
        return f"{local.split('+')[0]}@{domain}" if at else ""   # a+tag@x.com and a@x.com are one mailbox
    if field_name == "phone":
        return normalize_phone(text)
    if field_name == "website":
        return normalize_domain(text)
    if field_name == "social_links":
        parts = urlsplit(text if "://" in text else "https://" + text)
        host = (parts.hostname or "").lower().strip(".")
        for prefix in ("www.", "m.", "mobile.", "web.", "mbasic."):
            host = host.removeprefix(prefix)
        return (host + parts.path.rstrip("/")).lower()
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


def staleness(field_name: str, observed_at: datetime | None, now: datetime | None = None) -> float:
    """1.0 when fresh, halves every half-life, never below MIN_DECAY. Unknown age counts as one half-life."""
    half = HALF_LIFE_DAYS[field_name]
    if observed_at is None:
        return 0.5
    now = now or utcnow()
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    age = max((now - observed_at).total_seconds() / 86400.0, 0.0)
    return max(0.5 ** (age / half), MIN_DECAY)


def observation_score(item: FieldValue, now: datetime | None = None) -> float:
    base = item.confidence or SOURCE_RELIABILITY[item.source_type]
    score = base * staleness(item.field, item.observed_at, now)
    if item.verified == "verified":
        score *= VERIFIED_BONUS
    elif item.verified == "failed":
        score *= FAILED_FACTOR
    return min(score, 1.0)


@dataclass
class MergeResult:
    field: str
    best: FieldValue | None = None
    confidence: float = 0.0
    runner_up: FieldValue | None = None
    conflict: bool = False
    corroborated_by: list[str] = field(default_factory=list)  # source types that agree with the winner

    def final_value(self) -> FieldValue | None:
        return replace(self.best, confidence=round(self.confidence, 3)) if self.best else None


def merge_field(field_name: str, observations: list[FieldValue], now: datetime | None = None) -> MergeResult:
    items = [o for o in observations if o.field == field_name and canonical(field_name, o.value)]
    result = MergeResult(field_name)
    if not items:
        return result
    groups: dict[str, list[FieldValue]] = {}
    for item in items:
        groups.setdefault(canonical(field_name, item.value), []).append(item)

    def group_score(group: list[FieldValue]) -> float:
        # one vote per source type (a source repeating itself is not corroboration); noisy-or across types
        per_type: dict[str, float] = {}
        for item in group:
            per_type[item.source_type] = max(per_type.get(item.source_type, 0.0), observation_score(item, now))
        miss = 1.0
        for score in per_type.values():
            miss *= 1.0 - score
        return 1.0 - miss

    ranked = sorted(groups.items(), key=lambda kv: (-group_score(kv[1]),
                                                    min(SOURCE_RANK[i.source_type] for i in kv[1]), kv[0]))
    top_key, top_group = ranked[0]
    winner = max(top_group, key=lambda i: (observation_score(i, now), -SOURCE_RANK[i.source_type]))
    result.best = winner
    result.confidence = group_score(top_group)
    result.corroborated_by = sorted({i.source_type for i in top_group if i is not winner
                                     and i.source_type != winner.source_type})
    if len(ranked) > 1:
        rival_group = ranked[1][1]
        rival = max(rival_group, key=lambda i: observation_score(i, now))
        result.runner_up = rival
        result.conflict = True
        result.confidence *= 1.0 - CONFLICT_PENALTY * group_score(rival_group)
    result.confidence = round(min(max(result.confidence, 0.0), 1.0), 4)
    return result


def merge_all(observations: list[FieldValue], now: datetime | None = None) -> dict[str, MergeResult]:
    names = {o.field for o in observations}
    return {name: merge_field(name, observations, now) for name in sorted(names)}
