"""The animated-slide video service: scenes drawn from fixed, safe templates by the server (no outside video model).

``generate_scene`` reads the scene's readable lines (headline, text, items...), draws them frame by frame and returns a
silent MP4. The drawing is injected (``make_clip``); a bench without a browser has no such service and routing skips it.
Free to run: the only cost is the AI that planned the scenes, which is counted separately in the run log.
"""

from __future__ import annotations

from collections.abc import Callable

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media.video.html_scenes import SHAPES

PROVIDER, MODEL = "reckon", "html-scenes"


class HtmlSceneVideoProvider:
    provider = PROVIDER

    def __init__(self, make_clip: Callable[[str, float, str], bytes], model: str = MODEL, price_per_second: float = 0.0):
        self.make_clip, self.model, self.price = make_clip, model, price_per_second

    def estimate_cost(self, seconds: float, aspect_ratio: str, tier: str) -> float:
        return round(self.price * float(seconds), 6)

    def generate_scene(self, prompt: str, seconds: float, aspect_ratio: str,
                       reference_bytes: list[bytes]) -> tuple[bytes, dict]:
        if not isinstance(prompt, str) or not prompt.strip() or aspect_ratio not in SHAPES or seconds <= 0:
            raise ValidationFailed("The scene description is not valid.", "html scene input")
        data = self.make_clip(prompt, float(seconds), aspect_ratio)
        return data, {"seconds": seconds, "provider": self.provider, "model": self.model}
