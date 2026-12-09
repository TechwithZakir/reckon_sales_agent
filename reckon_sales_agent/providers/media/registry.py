"""Image model registry (pure). Seed defaults live here; the Model Registry DocType (System Manager only) overrides.

A registry entry is the contract's ``ModelSpec`` plus what routing needs: tier, languages, reference support and a
priority. Prices are effective-dated ``PriceTier`` rows (unit ``image``); the seeds are planning estimates the owner
must confirm against the vendors' price pages before relying on them for billing.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from reckon_sales_agent.contracts.providers import ModelSpec, PriceTier, ProviderCapability

Tier = str  # "economy" | "standard" | "premium"
TIERS = ("economy", "standard", "premium")


class ImageModelEntry(BaseModel):
    spec: ModelSpec
    tier: str = "standard"
    languages: list[str] = Field(default_factory=lambda: ["English"])
    supports_reference: bool = False
    priority: int = 100                 # lower wins among equals
    enabled: bool = True

    @property
    def key(self) -> str:
        return f"{self.spec.provider}/{self.spec.model}"

    def price_per_image(self, on: date | None = None) -> float:
        """Latest price whose effective date has passed (a future-dated price does not apply yet)."""
        on = on or date.today()
        current = [p for p in self.spec.pricing if p.unit == "image" and p.effective_from <= on]
        if not current:
            raise ValueError(f"no image price for {self.key}")
        return max(current, key=lambda p: p.effective_from).price


def _spec(provider: str, model: str, name: str, price: float, retention: str, inputs: list[str]) -> ModelSpec:
    return ModelSpec(provider=provider, model=model, display_name=name, capabilities=[ProviderCapability.IMAGE],
                     input_modalities=inputs, output_modalities=["image"],
                     pricing=[PriceTier(effective_from=date(2026, 1, 1), unit="image", price=price)],
                     retention_policy=retention)


SEED_MODELS: tuple[ImageModelEntry, ...] = (
    ImageModelEntry(spec=_spec("fake", "fake-image-1", "Test image maker", 0.0, "none", ["text", "image"]),
                    tier="economy", languages=["English", "Bangla"], supports_reference=True, priority=900),
    ImageModelEntry(spec=_spec("gemini", "gemini-2.5-flash-image", "Gemini image (fast)", 0.04, "gemini-api-default",
                               ["text", "image"]),
                    tier="economy", languages=["English", "Bangla"], supports_reference=True, priority=20),
    ImageModelEntry(spec=_spec("openai", "gpt-image-1", "OpenAI image (standard)", 0.07, "openai-api-default",
                               ["text", "image"]),
                    tier="standard", languages=["English", "Bangla"], supports_reference=True, priority=10),
    ImageModelEntry(spec=_spec("openai", "gpt-image-1.5", "OpenAI image (premium)", 0.15, "openai-api-default",
                               ["text", "image"]),
                    tier="premium", languages=["English", "Bangla"], supports_reference=True, priority=10),
)


def entry_from_row(row: dict) -> ImageModelEntry:
    """Build an entry from a Model Registry DocType row (plain dict). Raises ValueError on bad data."""
    price = float(row.get("price_per_image") or 0)
    spec = ModelSpec(
        provider=str(row["provider"]).strip().lower(), model=str(row["model"]).strip(),
        display_name=row.get("display_name") or row["model"], capabilities=[ProviderCapability.IMAGE],
        input_modalities=["text", "image"] if row.get("supports_reference") else ["text"],
        output_modalities=["image"], availability=row.get("availability") or "available", region=row.get("region"),
        pricing=[PriceTier(effective_from=row.get("effective_from") or date(2026, 1, 1), unit="image", price=price)],
        retention_policy=row.get("retention_policy") or "",
        tenant_allowlist=[c.strip() for c in (row.get("tenant_allowlist") or "").splitlines() if c.strip()])
    languages = [x.strip() for x in (row.get("languages") or "English").replace(",", "\n").splitlines() if x.strip()]
    tier = row.get("tier") or "standard"
    if tier not in TIERS:
        raise ValueError(f"unknown tier {tier!r}")
    return ImageModelEntry(spec=spec, tier=tier, languages=languages, supports_reference=bool(row.get("supports_reference")),
                           priority=int(row.get("priority") or 100), enabled=bool(row.get("enabled", 1)))


def merge_registry(rows: list[dict], include_seeds: bool = True) -> list[ImageModelEntry]:
    """Rows override seeds with the same provider/model; bad rows are skipped, never fatal."""
    merged: dict[str, ImageModelEntry] = {e.key: e for e in SEED_MODELS} if include_seeds else {}
    for row in rows:
        try:
            entry = entry_from_row(row)
        except (KeyError, ValueError):
            continue
        merged[entry.key] = entry
    return list(merged.values())
