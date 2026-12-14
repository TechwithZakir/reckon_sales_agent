"""Typed per-field enrichment contract (pure: no Frappe imports)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone

FIELDS = ("website", "phone", "email", "address", "category", "social_links", "decision_maker_name",
          "decision_maker_title")

# Source types, most reliable first. Reliability is the starting confidence a single observation earns.
SOURCE_RELIABILITY = {
    "places_api": 0.95,
    "onsite_jsonld": 0.85,
    "onsite_contact_link": 0.80,  # tel: / mailto: on the business's own site
    "onsite_text": 0.60,
    "paid_provider": 0.70,
    "directory": 0.50,
    "search_snippet": 0.35,
    "manual": 0.90,
}
SOURCE_RANK = {name: i for i, name in enumerate(SOURCE_RELIABILITY)}  # ties broken by declaration order

VERIFIED = ("unverified", "verified", "failed")
# Days after which an observation of this field is worth half as much (staleness half-life).
HALF_LIFE_DAYS = {"website": 730, "phone": 365, "email": 270, "address": 730, "category": 1095,
                  "social_links": 365, "decision_maker_name": 180, "decision_maker_title": 180}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class FieldValue:
    field: str
    value: str
    source_type: str
    source_url: str = ""
    observed_at: datetime | None = None
    method: str = ""
    confidence: float = 0.0  # 0-1; 0 means "use the source default"
    verified: str = "unverified"

    def __post_init__(self):
        if self.field not in FIELDS:
            raise ValueError(f"Unknown enrichment field: {self.field}")
        if self.source_type not in SOURCE_RELIABILITY:
            raise ValueError(f"Unknown source type: {self.source_type}")
        if self.verified not in VERIFIED:
            raise ValueError(f"Unknown verified status: {self.verified}")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")

    def as_row(self) -> dict:
        row = asdict(self)
        row["observed_at"] = self.observed_at.isoformat() if self.observed_at else ""
        return row
