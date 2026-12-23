"""Deterministic video provider for tests and sandbox smoke runs. No network, no SDK, no key.

By default the clip is NOT a playable MP4 (real-media mode, given a ``clip_maker``, returns a genuine one): it is a documented placeholder byte format that ``media/video/fake_runner.py`` (the fake
FFmpeg runner) understands. A real FFmpeg rejects it, so a bench with real FFmpeg needs a real video provider.

Placeholder format: ``b"RSAFAKEVIDEO1\\n"`` + one JSON line ``{"seconds", "width", "height", "audio", "subtitles",
"seed"}`` + ``b"\\n"`` + 2048 filler bytes.
"""

from __future__ import annotations

import hashlib
import json

from reckon_sales_agent.contracts.errors import ValidationFailed

MAGIC = b"RSAFAKEVIDEO1\n"
FAKE_SIZES = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (720, 720), "4:5": (720, 900)}


def make_fake_clip(seconds: float, width: int, height: int, seed: str = "", audio: bool = False,
                   subtitles: bool = False) -> bytes:
    header = json.dumps({"seconds": round(float(seconds), 3), "width": int(width), "height": int(height),
                         "audio": bool(audio), "subtitles": bool(subtitles), "seed": seed}, sort_keys=True)
    return MAGIC + header.encode("ascii") + b"\n" + b"\x00" * 2048


def parse_fake_clip(data: bytes) -> dict | None:
    if not data.startswith(MAGIC):
        return None
    try:
        return json.loads(data[len(MAGIC):].split(b"\n", 1)[0].decode("ascii"))
    except ValueError:
        return None


class FakeVideoProvider:
    provider = "fake"

    def __init__(self, model: str = "fake-video-1", price_per_second: float = 0.0,
                 fail_with: list[Exception] | None = None, clip_maker=None):
        """``clip_maker(seconds, width, height) -> bytes`` switches on real-media mode: genuine tiny MP4s."""
        self.model, self.price, self.clip_maker = model, price_per_second, clip_maker
        self.fail_with = list(fail_with or [])
        self.calls: list[dict] = []

    def estimate_cost(self, seconds: float, aspect_ratio: str, tier: str) -> float:
        return round(self.price * float(seconds), 6)

    def generate_scene(self, prompt: str, seconds: float, aspect_ratio: str,
                       reference_bytes: list[bytes]) -> tuple[bytes, dict]:
        if not isinstance(prompt, str) or not prompt.strip() or aspect_ratio not in FAKE_SIZES or seconds <= 0:
            raise ValidationFailed("The scene description is not valid.", "fake video input")
        self.calls.append({"seconds": seconds, "aspect_ratio": aspect_ratio, "references": len(reference_bytes),
                           "prompt_chars": len(prompt)})
        if self.fail_with:
            raise self.fail_with.pop(0)
        width, height = FAKE_SIZES[aspect_ratio]
        seed = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]
        body = (self.clip_maker(seconds, width, height) if self.clip_maker
                else make_fake_clip(seconds, width, height, seed))
        return body, {"seconds": seconds, "provider": self.provider,
                                                              "model": self.model}
