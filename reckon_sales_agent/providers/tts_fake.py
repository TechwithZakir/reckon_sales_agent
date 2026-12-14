"""Deterministic text-to-speech for tests and sandbox smoke runs: a real, valid, quiet WAV file.

The narration text is also stored in a private ``rsat`` chunk after the audio so the fake transcription can read it
back; real players ignore unknown chunks. Speaking speed is fixed at ``CHARS_PER_SECOND``.
"""

from __future__ import annotations

import math
import struct

from reckon_sales_agent.contracts.errors import ValidationFailed

SAMPLE_RATE = 8000
REAL_RATE = 16000
CHARS_PER_SECOND = 15.0
MAX_CHARS = 4000


def duration_for(text: str) -> float:
    return max(0.5, round(len(text) / CHARS_PER_SECOND, 3))


def make_real_wav(seconds: float, text: str = "") -> bytes:
    """A genuine 16-bit, 16 kHz mono WAV (built with ``struct``) with a clear sine tone; the narration text rides in a
    trailing private chunk that players ignore."""
    pcm = b"".join(struct.pack("<h", int(3000 * math.sin(2 * math.pi * 220 * n / REAL_RATE)))
                   for n in range(int(REAL_RATE * seconds)))
    fmt = struct.pack("<HHIIHH", 1, 1, REAL_RATE, REAL_RATE * 2, 2, 16)
    body = b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(pcm)) + pcm
    data = text.encode("utf-8")
    extra = b"rsat" + struct.pack("<I", len(data)) + data + (b"\x00" if len(data) % 2 else b"")
    body += extra
    return b"RIFF" + struct.pack("<I", len(body)) + body


def make_wav(seconds: float, text: str = "") -> bytes:
    samples = int(SAMPLE_RATE * seconds)
    # a quiet 220 Hz tone: audible to level checks (mean about -30 dB), never clipping
    pcm = bytes(128 + int(12 * math.sin(2 * math.pi * 220 * n / SAMPLE_RATE)) for n in range(samples))
    data = text.encode("utf-8")
    extra = b"rsat" + struct.pack("<I", len(data)) + data + (b"\x00" if len(data) % 2 else b"")
    fmt = struct.pack("<HHIIHH", 1, 1, SAMPLE_RATE, SAMPLE_RATE, 1, 8)
    body = (b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(pcm)) + pcm
            + (b"\x00" if len(pcm) % 2 else b"") + extra)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def parse_wav(data: bytes) -> tuple[float, str] | None:
    """(duration seconds, embedded text) of a WAV made here or any 8-bit mono PCM WAV; None if not a WAV."""
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    pos, rate, size, text = 12, SAMPLE_RATE, 0, ""
    while pos + 8 <= len(data):
        tag, length = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + length]
        if tag == b"fmt " and len(body) >= 16:
            rate = struct.unpack("<I", body[8:12])[0] or SAMPLE_RATE      # bytes per second (any sample width)
        elif tag == b"data":
            size = length
        elif tag == b"rsat":
            text = body.decode("utf-8", "replace")
        pos += 8 + length + (length % 2)
    return (size / rate if rate else 0.0), text


class FakeTTSProvider:
    provider = "fake"

    def __init__(self, model: str = "fake-tts-1", price_per_char: float = 0.0, languages=("English", "Bangla"),
                 fail_with: list[Exception] | None = None, real_media: bool = False):
        self.model, self.price, self.languages = model, price_per_char, tuple(languages)
        self.real_media = real_media
        self.fail_with = list(fail_with or [])
        self.calls: list[dict] = []

    def supports(self, language: str) -> bool:
        return language in self.languages

    def estimate_cost(self, characters: int) -> float:
        return round(self.price * int(characters), 6)

    def voices(self, language: str) -> list[str]:
        return [f"fake-{language.lower()}-a", f"fake-{language.lower()}-b"] if self.supports(language) else []

    def synthesize(self, text: str, language: str, voice: str | None = None) -> tuple[bytes, dict]:
        if not text.strip() or len(text) > MAX_CHARS:
            raise ValidationFailed("The voiceover text is empty or too long.", "tts text length")
        if not self.supports(language):
            raise ValidationFailed(f"Voiceover is not available in {language} yet.", "tts language")
        if voice and voice not in self.voices(language):
            raise ValidationFailed("That voice is not available.", f"tts voice {voice!r}")
        self.calls.append({"characters": len(text), "language": language, "voice": voice or ""})
        if self.fail_with:
            raise self.fail_with.pop(0)
        seconds = duration_for(text)
        body = make_real_wav(seconds, text) if self.real_media else make_wav(seconds, text)
        return body, {"seconds": seconds, "characters": len(text), "format": "wav",
                                         "provider": self.provider, "model": self.model}
