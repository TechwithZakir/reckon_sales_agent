"""Deterministic image provider for tests and sandbox smoke runs. No network, no SDK, no key."""

from __future__ import annotations

import hashlib
import struct
import zlib

from reckon_sales_agent.contracts.providers import CostEstimate
from reckon_sales_agent.providers.media.base import (
    ImageResult,
    ImageUsage,
    check_inputs,
)

# Output size per aspect ratio: small, so tests and smoke runs stay fast.
FAKE_SIZES = {"1:1": (64, 64), "4:5": (64, 80), "9:16": (36, 64), "16:9": (64, 36), "1.91:1": (76, 40)}


def make_png(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    """A valid solid-colour 8-bit RGB PNG."""
    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class FakeImageProvider:
    provider = "fake"

    def __init__(self, model: str = "fake-image-1", price: float = 0.0, fail_with: list[Exception] | None = None):
        self.model, self.price = model, price
        self.fail_with = list(fail_with or [])
        self.calls: list[dict] = []

    def generate(self, prompt: str, aspect_ratio: str, reference_bytes: list[bytes]) -> ImageResult:
        check_inputs(prompt, aspect_ratio, reference_bytes)
        self.calls.append({"aspect_ratio": aspect_ratio, "references": len(reference_bytes), "prompt_chars": len(prompt)})
        if self.fail_with:
            raise self.fail_with.pop(0)
        digest = hashlib.sha256(prompt.encode("utf-8")).digest()
        width, height = FAKE_SIZES[aspect_ratio]
        return ImageResult(make_png(width, height, (digest[0], digest[1], digest[2])), "image/png",
                           ImageUsage(images=1), self.provider, self.model)

    def estimate_cost(self, aspect_ratio: str, reference_count: int = 0) -> CostEstimate:
        return CostEstimate(amount=self.price, basis="fake provider")
