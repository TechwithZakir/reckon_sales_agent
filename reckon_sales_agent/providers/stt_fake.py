"""Deterministic speech-to-text for tests and sandbox smoke runs. Reads the text the fake voice left in its WAV."""

from __future__ import annotations

import re

from reckon_sales_agent.contracts.errors import ProviderRejected, ValidationFailed
from reckon_sales_agent.providers.tts_fake import parse_wav


class FakeSTTProvider:
    provider = "fake"

    def __init__(self, model: str = "fake-stt-1", price_per_minute: float = 0.0, languages=("English", "Bangla"),
                 fail_with: list[Exception] | None = None):
        self.model, self.price, self.languages = model, price_per_minute, tuple(languages)
        self.fail_with = list(fail_with or [])
        self.calls: list[dict] = []

    def supports(self, language: str) -> bool:
        return language in self.languages

    def estimate_cost(self, seconds: float) -> float:
        return round(self.price * float(seconds) / 60.0, 6)

    def transcribe(self, audio: bytes, language: str) -> list[tuple[float, float, str]]:
        if not self.supports(language):
            raise ValidationFailed(f"Subtitles are not available in {language} yet.", "stt language")
        info = parse_wav(audio)
        if info is None:
            raise ProviderRejected("The audio could not be read.", "not a wav")
        self.calls.append({"bytes": len(audio), "language": language})
        if self.fail_with:
            raise self.fail_with.pop(0)
        duration, text = info
        sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", text) if s.strip()]
        if not sentences or duration <= 0:
            return []
        total = sum(len(s) for s in sentences)
        out, clock = [], 0.0
        for sentence in sentences:
            span = duration * len(sentence) / total
            out.append((round(clock, 3), round(clock + span, 3), sentence))
            clock += span
        return out
