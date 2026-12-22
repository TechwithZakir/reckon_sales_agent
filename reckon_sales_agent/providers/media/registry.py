"""Image model registry (pure). Seed defaults live here; the Model Registry DocType (System Manager only) overrides.

A registry entry is the contract's ``ModelSpec`` plus what routing needs: tier, languages, reference support and a
priority. Prices are effective-dated ``PriceTier`` rows (unit ``image``); the seeds are planning estimates the owner
must confirm against the vendors' price pages before relying on them for billing.
"""

from __future__ import annotations

import importlib
from datetime import date

from pydantic import BaseModel, Field

from reckon_sales_agent.contracts.providers import ModelSpec, PriceTier, ProviderCapability

Tier = str  # "economy" | "standard" | "premium"
TIERS = ("economy", "standard", "premium")
CAPABILITIES = ("image", "video", "tts", "stt")   # Model Registry ``capability`` values; a row without one is an image row
UNIT_FOR = {"image": "image", "video": "second", "tts": "character", "stt": "minute"}


def row_capability(row: dict) -> str:
    """The row's capability, lower-cased; rows saved before the field existed are image rows."""
    return str(row.get("capability") or "image").strip().lower()


def rows_for(capability_or_rows, capability_or_none=None) -> list[dict]:
    """Model Registry rows of one capability (``image``, ``video``, ``tts`` or ``stt``), plain dicts, in stored order.

    Call as ``rows_for("video")`` to read this site's Model Registry (lazy Frappe import), or as
    ``rows_for(rows, "video")`` / ``rows_for("video", rows)`` to filter rows you already read. Disabled rows are
    returned (routing decides); each dict gets ``capability`` and ``unit`` filled in. Seeded defaults are not rows:
    ``merge_registry`` (images) and the video registry's ``merge_video_registry`` add them when no row overrides.
    """
    if isinstance(capability_or_rows, str):
        capability, rows = capability_or_rows, capability_or_none
    else:
        rows, capability = capability_or_rows, capability_or_none
    capability = str(capability or "").strip().lower()
    if capability not in CAPABILITIES:
        raise ValueError(f"unknown capability {capability!r}")
    if rows is None:
        frappe = importlib.import_module("frappe")      # only when a caller reads this site's registry

        rows = [dict(r) for r in frappe.get_all("Model Registry", fields=["*"])]
    out = []
    for row in rows:
        if row_capability(row) == capability:
            out.append({**row, "capability": capability, "unit": row.get("unit") or UNIT_FOR[capability]})
    return out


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
    # Claude draws flat graphics as SVG and the server renders them (providers/media/image_claude_svg.py). No image key is
    # needed: it uses the Company's own AI. Planning price from the live test (sonnet-5-5: about USD 0.03 a graphic).
    ImageModelEntry(spec=_spec("anthropic", "claude-svg-designer", "Claude-drawn graphic (banners, slides)", 0.05,
                               "anthropic-api-default", ["text"]),
                    tier="economy", languages=["English", "Bangla"], supports_reference=False, priority=30),
    ImageModelEntry(spec=_spec("openai", "gpt-image-2.6-flare", "OpenAI image (fast)", 0.05, "openai-api-default",
                               ["text", "image"]),
                    tier="standard", languages=["English", "Bangla"], supports_reference=True, priority=10),
    ImageModelEntry(spec=_spec("openai", "gpt-image-2.6-sunburst", "OpenAI image (detailed)", 0.15, "openai-api-default",
                               ["text", "image"]),
                    tier="premium", languages=["English", "Bangla"], supports_reference=True, priority=10),
)


def entry_from_row(row: dict) -> ImageModelEntry:
    """Build an entry from a Model Registry DocType row (plain dict). Raises ValueError on bad data."""
    if row_capability(row) != "image":
        raise ValueError("not an image row")
    price = float(row.get("price_per_image") or row.get("unit_price") or 0)
    modalities_in = [m.strip() for m in str(row.get("input_modalities") or "").replace(",", "\n").splitlines() if m.strip()]
    modalities_out = [m.strip() for m in str(row.get("output_modalities") or "").replace(",", "\n").splitlines() if m.strip()]
    spec = ModelSpec(
        provider=str(row["provider"]).strip().lower(), model=str(row["model"]).strip(),
        display_name=row.get("display_name") or row["model"], capabilities=[ProviderCapability.IMAGE],
        input_modalities=modalities_in or (["text", "image"] if row.get("supports_reference") else ["text"]),
        output_modalities=modalities_out or ["image"], context_limit=row.get("context_limit") or None,
        structured_output=bool(row.get("structured_output")), availability=row.get("availability") or "available", region=row.get("region"),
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
    """Image rows override seeds with the same provider/model; bad rows and rows of other capabilities (video, voice,
    transcription) are skipped, never fatal. With no rows the seeded defaults stand."""
    merged: dict[str, ImageModelEntry] = {e.key: e for e in SEED_MODELS} if include_seeds else {}
    for row in rows:
        if row_capability(row) != "image":
            continue
        try:
            entry = entry_from_row(row)
        except (KeyError, ValueError, TypeError):
            continue
        merged[entry.key] = entry
    return list(merged.values())
