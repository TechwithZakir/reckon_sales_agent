"""Duration and platform presets (design 7.1 Video Studio; pure, no Frappe).

Durations: the design supports exactly 10, 15, 20 and 30 second videos. The frozen contract keeps its wider limits
(5 to 60 seconds); this module narrows what the Video Studio accepts to the design's four presets.

Platforms: one output size per placement. ``instagram_feed`` is 4:5, which is not an original aspect ratio in the
frozen contract, so it is only produced as a derived version of a finished video (``VideoStudioService.queue_platform_version``).
"""

from __future__ import annotations

from dataclasses import dataclass

from reckon_sales_agent.contracts.errors import ValidationFailed

DURATION_PRESETS = (10, 15, 20, 30)


@dataclass(frozen=True)
class PlatformPreset:
    key: str
    label: str
    aspect_ratio: str
    width: int
    height: int
    max_seconds: int          # the placement's own limit; a longer video is refused for that placement


PLATFORMS: dict[str, PlatformPreset] = {p.key: p for p in (
    PlatformPreset("reels", "Instagram Reels", "9:16", 720, 1280, 90),
    PlatformPreset("tiktok", "TikTok", "9:16", 720, 1280, 180),
    PlatformPreset("shorts", "YouTube Shorts", "9:16", 720, 1280, 60),
    PlatformPreset("square", "Square post", "1:1", 720, 720, 60),
    PlatformPreset("instagram_feed", "Instagram feed", "4:5", 720, 900, 60),
    PlatformPreset("landscape", "Wide video (YouTube, website)", "16:9", 1280, 720, 600),
)}


def check_duration(seconds: float) -> float:
    """The target length must be one of the preset lengths."""
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        raise ValidationFailed("Choose 10, 15, 20 or 30 seconds.", f"duration {seconds!r}") from None
    if value not in DURATION_PRESETS:
        raise ValidationFailed("Choose 10, 15, 20 or 30 seconds.", f"duration {seconds!r} is not a preset")
    return value


def platform(key: str) -> PlatformPreset:
    preset = PLATFORMS.get(str(key or ""))
    if preset is None:
        raise ValidationFailed("Choose where the video will be shown.", f"unknown platform {key!r}")
    return preset
