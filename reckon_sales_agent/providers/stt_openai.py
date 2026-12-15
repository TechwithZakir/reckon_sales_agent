"""OpenAI transcription adapter (segment timestamps). The ``openai`` SDK is imported lazily, only in this file.

Verified against openai 3.x: ``client.audio.transcriptions.create(file=(name, bytes, mime), model="gpt-transcribe" (or "whisper-1"),
response_format="verbose_json", timestamp_granularities=["segment"], language=<ISO 639-1>)`` returns a
``TranscriptionVerbose`` with ``.segments`` (each with ``start``, ``end``, ``text``; may be None) and ``.duration``.
whisper-1 ends 2027-02-26; gpt-transcribe ($0.0045 a minute, developers.openai.com, read 2026-12-15) replaces it.
Segment timestamps and Bangla ("bn") are NOT confirmed for gpt-transcribe on the vendor pages: run the real test
before relying on either.
The audio is sent to the vendor for this one call and is not kept by Reckon; the returned text is not stored.
"""

from __future__ import annotations

from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    ValidationFailed,
)
from reckon_sales_agent.providers.media.base import translate_sdk_error

CONFIG_KEY = "rsa_openai_api_key"
LANGUAGE_CODES = {"English": "en", "Bangla": "bn"}
DEFAULT_TIMEOUT = 180.0
MAX_AUDIO_BYTES = 24 * 1024 * 1024


class OpenAISTTProvider:
    provider = "openai"

    def __init__(self, api_key: str = "", model: str = "gpt-transcribe", price_per_minute: float = 0.0045,
                 languages: tuple[str, ...] = ("English", "Bangla"), timeout: float = DEFAULT_TIMEOUT, client=None):
        self._api_key, self.model, self.price = api_key, model, price_per_minute
        self.languages, self.timeout, self._client = tuple(languages), timeout, client

    def __repr__(self) -> str:
        return f"OpenAISTTProvider(model={self.model!r})"

    def supports(self, language: str) -> bool:
        return language in self.languages and language in LANGUAGE_CODES

    def estimate_cost(self, seconds: float) -> float:
        return round(self.price * float(seconds) / 60.0, 6)

    def _get_client(self):
        if self._client is None:
            if not self._api_key:
                raise ProviderRejected("Subtitles are not set up yet. Ask your administrator.", "openai key missing",
                                       code="provider_auth")
            import openai  # lazy

            self._client = openai.OpenAI(api_key=self._api_key, timeout=self.timeout, max_retries=0)
        return self._client

    def transcribe(self, audio: bytes, language: str) -> list[tuple[float, float, str]]:
        if not self.supports(language):
            raise ValidationFailed(f"Subtitles are not available in {language} yet.", f"stt language {language!r}")
        if not audio or len(audio) > MAX_AUDIO_BYTES:
            raise ValidationFailed("The audio is empty or too large to transcribe.", "stt audio size")
        client = self._get_client()
        try:
            response = client.audio.transcriptions.create(
                file=("voice.mp3", audio, "audio/mpeg"), model=self.model, response_format="verbose_json",
                timestamp_granularities=["segment"], language=LANGUAGE_CODES[language], timeout=self.timeout)
        except Exception as exc:  # noqa: BLE001
            raise translate_sdk_error(exc) from None
        segments = getattr(response, "segments", None)
        if segments is None:
            raise ProviderUnavailable("The transcription service returned no timing. Try again.", "no segments")
        out = []
        for seg in segments:
            text = str(getattr(seg, "text", "") or "").strip()
            if text:
                out.append((float(getattr(seg, "start", 0.0)), float(getattr(seg, "end", 0.0)), text))
        return out
