"""Video, voice and transcription model registry and routing (pure; extends the Phase 3 image registry).

An entry is the same shape as an image entry (``ImageModelEntry``: spec, tier, languages, priority, enabled) with one
price whose unit depends on the capability: video per ``second``, text-to-speech per ``character``, speech-to-text per
``minute``. The seed prices are planning estimates the owner must confirm on the vendors' price pages. The video vendor is Google (Gemini API, ``gemini-omni-1.2-flash``); it is routed only when ``rsa_google_ai_api_key`` is
set (see ``media/video/service.py``). The test entry needs ``rsa_media_allow_fake``.

Routing filters by capability, availability, language, tenant allowlist (model list and the Company's allowed
providers) and a per-unit price limit; it orders by the asked tier first, then cheaper, then dearer, then priority.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from reckon_sales_agent.contracts.errors import BudgetExceeded, ValidationFailed
from reckon_sales_agent.contracts.providers import ModelSpec, PriceTier, ProviderCapability
from reckon_sales_agent.providers.media.registry import TIERS, ImageModelEntry
from reckon_sales_agent.providers.media.routing import RouteDecision, _order

UNITS = {ProviderCapability.VIDEO: "second", ProviderCapability.TTS: "character", ProviderCapability.STT: "minute"}
PLAIN_NAME = {ProviderCapability.VIDEO: "video", ProviderCapability.TTS: "voice", ProviderCapability.STT: "transcription"}


class VideoModelEntry(ImageModelEntry):
    """A video, voice or transcription model."""

    @property
    def capability(self) -> ProviderCapability:
        return self.spec.capabilities[0]

    @property
    def unit(self) -> str:
        return UNITS[self.capability]

    def unit_price(self, on: date | None = None) -> float:
        on = on or date.today()
        current = [p for p in self.spec.pricing if p.unit == self.unit and p.effective_from <= on]
        if not current:
            raise ValueError(f"no {self.unit} price for {self.key}")
        return max(current, key=lambda p: p.effective_from).price


def _entry(provider: str, model: str, name: str, capability: ProviderCapability, price: float, retention: str,
           tier: str, languages: list[str], priority: int, inputs: list[str], outputs: list[str]) -> VideoModelEntry:
    spec = ModelSpec(provider=provider, model=model, display_name=name, capabilities=[capability],
                     input_modalities=inputs, output_modalities=outputs,
                     pricing=[PriceTier(effective_from=date(2026, 1, 1), unit=UNITS[capability], price=price)],
                     retention_policy=retention)
    return VideoModelEntry(spec=spec, tier=tier, languages=languages, priority=priority)


BOTH = ["English", "Bangla"]
# OpenAI shut-down dates (developers.openai.com/api/docs/deprecations, read 2026-12-15). From the date on, the router
# no longer picks the model, so voice and subtitles move to the next provider without a code change.
RETIRES_ON: dict[str, date] = {
    "openai/gpt-4o-mini-tts": date(2027, 1, 6), "openai/tts-1-hd": date(2027, 1, 6),
    "openai/whisper-1": date(2027, 2, 26),
}
SEED_VIDEO_MODELS: tuple[VideoModelEntry, ...] = (
    _entry("fake", "fake-video-1", "Test video maker", ProviderCapability.VIDEO, 0.0, "none", "economy", BOTH, 900,
           ["text"], ["video"]),
    # Google video through the Gemini API (Veo 3.1 preview ids were shut down 2026-10-22; this is Google's named
    # replacement). $12 per 1M video tokens = about $0.07 a second at 720p (read 2026-12-16). Off until the key is set.
    _entry("google", "gemini-omni-1.2-flash", "Google video (Gemini Omni Flash)", ProviderCapability.VIDEO, 0.07,
           "google-ai-default", "standard", ["English", "Bangla"], 20, ["text", "image"], ["video"]),
    # Animated slides drawn by the server itself from fixed templates (Chromium + FFmpeg). Free per second; only routed
    # when the bench can draw (see ``VideoSettings.html_video_ready``). Needs no outside key.
    _entry("reckon", "html-scenes", "Animated slides (made by Reckon, no extra cost)", ProviderCapability.VIDEO, 0.0,
           "none", "economy", BOTH, 5, ["text"], ["video"]),
    _entry("fake", "fake-tts-1", "Test voice", ProviderCapability.TTS, 0.0, "none", "economy", BOTH, 900,
           ["text"], ["audio"]),
    _entry("fake", "fake-stt-1", "Test transcription", ProviderCapability.STT, 0.0, "none", "economy", BOTH, 900,
           ["audio"], ["text"]),
    # Planning estimates (USD). English voice only until the vendor confirms Bangla speech output.
    _entry("openai", "gpt-4o-mini-tts", "OpenAI voice (standard, ends 2027-01-06)", ProviderCapability.TTS, 0.000015,
           "openai-api-default", "standard", ["English"], 10, ["text"], ["audio"]),
    _entry("openai", "tts-1-hd", "OpenAI voice (premium, ends 2027-01-06)", ProviderCapability.TTS, 0.00003, "openai-api-default",
           "premium", ["English"], 10, ["text"], ["audio"]),
    # Google Cloud TTS: Bangla is the bn-IN locale (no bn-BD exists). PRICES ARE UNVERIFIED planning estimates: the
    # pricing page could not be read; the owner must confirm them (or override the rows in the Model Registry).
    _entry("google", "google-tts-standard", "Google voice (standard)", ProviderCapability.TTS, 0.000004,
           "google-cloud-default", "economy", BOTH, 20, ["text"], ["audio"]),
    _entry("google", "google-tts-wavenet", "Google voice (natural)", ProviderCapability.TTS, 0.000016,
           "google-cloud-default", "standard", BOTH, 20, ["text"], ["audio"]),
    _entry("openai", "gpt-transcribe", "OpenAI transcription (Bangla not yet confirmed)", ProviderCapability.STT, 0.0045,
           "openai-api-default", "standard", BOTH, 10, ["audio"], ["text"]),
    _entry("openai", "whisper-1", "OpenAI transcription (older, ends 2027-02-26)", ProviderCapability.STT, 0.006,
           "openai-api-default", "standard", BOTH, 20, ["audio"], ["text"]),
)


def entry_from_row(row: dict) -> VideoModelEntry:
    """Build an entry from a registry row (plain dict) with ``capability`` video, tts or stt. Raises ValueError."""
    capability = ProviderCapability(str(row["capability"]).strip().lower())
    if capability not in UNITS:
        raise ValueError("not a video capability")
    tier = row.get("tier") or "standard"
    if tier not in TIERS:
        raise ValueError(f"unknown tier {tier!r}")
    spec = ModelSpec(
        provider=str(row["provider"]).strip().lower(), model=str(row["model"]).strip(),
        display_name=row.get("display_name") or row["model"], capabilities=[capability],
        availability=row.get("availability") or "available", region=row.get("region"),
        pricing=[PriceTier(effective_from=row.get("effective_from") or date(2026, 1, 1), unit=UNITS[capability],
                           price=float(row["unit_price"]))],
        retention_policy=row.get("retention_policy") or "",
        tenant_allowlist=[c.strip() for c in (row.get("tenant_allowlist") or "").splitlines() if c.strip()])
    languages = [x.strip() for x in (row.get("languages") or "English").replace(",", "\n").splitlines() if x.strip()]
    return VideoModelEntry(spec=spec, tier=tier, languages=languages, priority=int(row.get("priority") or 100),
                           enabled=bool(row.get("enabled", 1)))


def merge_video_registry(rows: list[dict], include_seeds: bool = True) -> list[VideoModelEntry]:
    """Rows override seeds with the same provider/model; bad or non-video rows are skipped, never fatal."""
    merged: dict[str, VideoModelEntry] = (
        {e.key + "|" + e.capability.value: e for e in SEED_VIDEO_MODELS} if include_seeds else {})
    for row in rows:
        if str(row.get("capability") or "").strip().lower() not in {c.value for c in UNITS}:
            continue
        try:
            entry = entry_from_row(row)
        except (KeyError, ValueError, TypeError):
            continue
        merged[entry.key + "|" + entry.capability.value] = entry
    return list(merged.values())


@dataclass(frozen=True)
class VideoRouteRequest:
    company: str
    capability: ProviderCapability
    tier: str = "standard"
    language: str = "English"
    max_unit_price: float | None = None
    allowed_providers: frozenset[str] | None = None
    allow_fake: bool = False
    allow_cross_retention: bool = False
    allow_html: bool = False          # the server can draw animated slides (browser, FFmpeg, and a Bangla font for Bangla)
    exclude: frozenset[str] = field(default_factory=frozenset)


def _price(entry: VideoModelEntry) -> float:
    try:
        return entry.unit_price()
    except ValueError:
        return float("inf")


def _eligible(e: VideoModelEntry, req: VideoRouteRequest) -> bool:
    spec = e.spec
    if not e.enabled or spec.availability != "available" or e.capability != req.capability:
        return False
    if e.key in req.exclude or (spec.provider == "fake" and not req.allow_fake):
        return False
    if spec.provider == "reckon" and not req.allow_html:
        return False
    if e.key in RETIRES_ON and date.today() >= RETIRES_ON[e.key]:
        return False
    if req.language not in e.languages:
        return False
    if spec.tenant_allowlist and req.company not in spec.tenant_allowlist:
        return False
    return req.allowed_providers is None or spec.provider == "fake" or spec.provider in req.allowed_providers


def route_video(registry: list[VideoModelEntry], req: VideoRouteRequest) -> RouteDecision:
    """Primary model plus same-retention fallbacks. Plain errors when nothing fits (never a silent downgrade)."""
    if req.tier not in TIERS:
        raise ValidationFailed("Choose economy, standard or premium.", f"tier {req.tier!r}")
    what = PLAIN_NAME[req.capability]
    candidates = [e for e in registry if _eligible(e, req)]
    if not candidates:
        if req.capability == ProviderCapability.VIDEO:
            raise ValidationFailed("Video is ready when a Google key is added. Ask your administrator.", "no eligible video model")
        if req.capability == ProviderCapability.TTS and req.language != "English":
            raise ValidationFailed(f"Voiceover is not available in {req.language} yet. Turn the voiceover off or "
                                   "use English.", f"no tts for {req.language}")
        raise ValidationFailed(f"No {what} service is available for this request. Ask your administrator.",
                               f"no eligible {req.capability.value} model")
    affordable = [e for e in candidates if _price(e) < float("inf")
                  and (req.max_unit_price is None or _price(e) <= req.max_unit_price)]
    if not affordable:
        raise BudgetExceeded(f"Every available {what} service costs more than your spending limit.",
                             "no model within budget")
    ordered = _order(affordable, req.tier)
    primary = ordered[0]
    same = tuple(e for e in ordered[1:]
                 if req.allow_cross_retention or e.spec.retention_policy == primary.spec.retention_policy)
    return RouteDecision(primary, same, req)  # type: ignore[arg-type]  # next_fallback reads only primary/fallbacks
