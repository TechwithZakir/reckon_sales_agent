"""OpenAI text-to-speech adapter. The ``openai`` SDK is imported lazily, only in this file. Key: site config
``rsa_openai_api_key``.

OpenAI ends gpt-4o-mini-tts, tts-1 and tts-1-hd on 2027-01-06 (no /v1/audio/speech replacement); the router stops
picking them from that date (``video_registry.RETIRES_ON``) and Google TTS (bn-IN for Bangla) takes over.

Verified against openai 3.x: ``client.audio.speech.create(model, voice, input, response_format, timeout)`` returns
``HttpxBinaryResponseContent`` whose ``.content`` (or ``.read()``) is the audio bytes; the input limit is 4096
characters. Bangla speech is not offered by this adapter (``languages`` defaults to English); a registry row may widen
the list once the vendor confirms support.
"""

from __future__ import annotations

from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    ValidationFailed,
)
from reckon_sales_agent.providers.media.base import translate_sdk_error

CONFIG_KEY = "rsa_openai_api_key"
MAX_CHARS = 4000
DEFAULT_VOICE = "alloy"
BUILTIN_VOICES = ("alloy", "ash", "ballad", "coral", "echo", "fable", "onyx", "nova", "sage", "shimmer", "verse",
                  "marin", "cedar")
DEFAULT_TIMEOUT = 120.0
MAX_AUDIO_BYTES = 25 * 1024 * 1024


class OpenAITTSProvider:
    provider = "openai"

    def __init__(self, api_key: str = "", model: str = "gpt-4o-mini-tts", price_per_char: float = 0.000015,
                 languages: tuple[str, ...] = ("English",), voice: str = DEFAULT_VOICE, timeout: float = DEFAULT_TIMEOUT,
                 client=None):
        self._api_key, self.model, self.price = api_key, model, price_per_char
        self.languages, self.voice, self.timeout, self._client = tuple(languages), voice, timeout, client

    def __repr__(self) -> str:
        return f"OpenAITTSProvider(model={self.model!r})"

    def supports(self, language: str) -> bool:
        return language in self.languages

    def estimate_cost(self, characters: int) -> float:
        return round(self.price * int(characters), 6)

    def _get_client(self):
        if self._client is None:
            if not self._api_key:
                raise ProviderRejected("Voiceover is not set up yet. Ask your administrator.", "openai key missing",
                                       code="provider_auth")
            import openai  # lazy

            self._client = openai.OpenAI(api_key=self._api_key, timeout=self.timeout, max_retries=0)
        return self._client

    def voices(self, language: str) -> list[str]:
        """The built-in voices (list from the installed SDK's ``SpeechCreateParams`` docs); English only here."""
        return list(BUILTIN_VOICES) if self.supports(language) else []

    def synthesize(self, text: str, language: str, voice: str | None = None) -> tuple[bytes, dict]:
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_CHARS:
            raise ValidationFailed("The voiceover text is empty or too long.", "tts text length")
        if not self.supports(language):
            raise ValidationFailed(f"Voiceover is not available in {language} yet. Turn the voiceover off or use "
                                   "English.", f"tts language {language!r}")
        if voice and voice not in BUILTIN_VOICES:
            raise ValidationFailed("That voice is not available.", f"tts voice {voice!r}")
        client = self._get_client()
        try:
            response = client.audio.speech.create(model=self.model, voice=voice or self.voice, input=text,
                                                  response_format="mp3", timeout=self.timeout)
            data = response.content if hasattr(response, "content") else response.read()
        except Exception as exc:  # noqa: BLE001 - typed error only; SDK text can echo the key or the script
            raise translate_sdk_error(exc) from None
        if not isinstance(data, bytes | bytearray) or not data or len(data) > MAX_AUDIO_BYTES:
            raise ProviderUnavailable("The voice service returned no audio. Try again.", "empty or oversized audio")
        return bytes(data), {"format": "mp3", "characters": len(text), "provider": self.provider, "model": self.model,
                             "voice": voice or self.voice}
