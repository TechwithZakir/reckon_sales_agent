"""Stub for a video vendor that is not chosen yet. Every call says so in plain words; nothing is sent anywhere.

Replace this with a real adapter (``video_<vendor>.py``, SDK imported lazily inside that file only) once the owner
chooses a vendor, and map the vendor name in ``video_factory.build_video_provider``.
"""

from __future__ import annotations

from reckon_sales_agent.contracts.errors import ProviderRejected

MESSAGE = "No video provider is set up yet. Ask your administrator to choose one."


class UnconfiguredVideoProvider:
    provider = "unconfigured"
    model = "none"

    def estimate_cost(self, seconds: float, aspect_ratio: str, tier: str) -> float:
        raise ProviderRejected(MESSAGE, "video provider not configured", code="provider_not_configured")

    def generate_scene(self, prompt: str, seconds: float, aspect_ratio: str,
                       reference_bytes: list[bytes]) -> tuple[bytes, dict]:
        raise ProviderRejected(MESSAGE, "video provider not configured", code="provider_not_configured")
