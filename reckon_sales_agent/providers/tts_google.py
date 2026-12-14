"""Google Cloud Text-to-Speech adapter (REST, no SDK). Key: site config ``rsa_google_tts_api_key`` (never logged).

Shapes verified on Google's reference pages (read 2026-12-13):
* ``POST https://texttospeech.googleapis.com/v1/text:synthesize`` with
  ``{"input": {"text": ...}, "voice": {"languageCode": ..., "name": ...}, "audioConfig": {"audioEncoding": "LINEAR16",
  "sampleRateHertz": ...}}``; the answer is ``{"audioContent": "<base64>"}``; LINEAR16 comes with a WAV header. The input
  limit is 5000 bytes, so longer scripts are cut at sentence ends and the WAV parts are joined here.
* ``GET https://texttospeech.googleapis.com/v1/voices?languageCode=bn-IN`` answers
  ``{"voices": [{"languageCodes": [...], "name": ..., "ssmlGender": ..., "naturalSampleRateHertz": ...}]}``.
* Bangla: Google lists the locale ``bn-IN`` (Standard, WaveNet and Chirp 3 HD voices). There is NO ``bn-BD`` locale, so
  the language "Bangla" maps to ``bn-IN``.
NOT verified from the pages: that an API key is accepted instead of OAuth (the pages only name the OAuth scope). The key is
sent in the ``X-Goog-Api-Key`` header, never in the URL; confirm with one real call on the sandbox before relying on it.
The per-million-character prices could not be read from the pricing page either; the registry seeds are planning
estimates the owner must confirm.
"""

from __future__ import annotations

import base64
import io
import re
import wave

from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.providers.media.base import status_error

CONFIG_KEY = "rsa_google_tts_api_key"
SYNTH_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
VOICES_URL = "https://texttospeech.googleapis.com/v1/voices"
LOCALES = {"English": "en-US", "Bangla": "bn-IN"}
MAX_BYTES = 4500                      # the API limit is 5000 bytes of input per call
SAMPLE_RATE = 24000
MAX_CHARS = 4000
MAX_AUDIO_BYTES = 40 * 1024 * 1024
VOICE_NAME = re.compile(r"^[a-z]{2,3}-[A-Z]{2}-[A-Za-z0-9\-]{1,60}$")


def split_text(text: str, limit: int = MAX_BYTES) -> list[str]:
    """Cut at sentence ends so every part is at most ``limit`` UTF-8 bytes (Bangla letters take three bytes each)."""
    parts, current = [], ""
    pieces = re.split(r"(?<=[.!?।])\s+|\n+", text.strip())
    for piece in (p for p in pieces if p):
        while len(piece.encode("utf-8")) > limit:                    # one very long sentence: cut by characters
            cut = len(piece)
            while len(piece[:cut].encode("utf-8")) > limit:
                cut -= 10
            parts.append(piece[:cut])
            piece = piece[cut:]
        if current and len((current + " " + piece).encode("utf-8")) > limit:
            parts.append(current)
            current = piece
        else:
            current = f"{current} {piece}".strip()
    if current:
        parts.append(current)
    return parts


def join_wavs(blobs: list[bytes]) -> bytes:
    """One WAV from several WAVs with the same format (all come from the same request settings)."""
    if len(blobs) == 1:
        return blobs[0]
    out, params = io.BytesIO(), None
    with wave.Wave_write(out) as target:  # in memory only: nothing is written to disk
        for blob in blobs:
            with wave.open(io.BytesIO(blob), "rb") as part:
                if params is None:
                    params = part.getparams()
                    target.setparams(params)
                elif part.getparams()[:3] != params[:3]:
                    raise ProviderUnavailable("The voice service returned mixed audio. Try again.", "wav params differ")
                target.writeframes(part.readframes(part.getnframes()))
    return out.getvalue()


class GoogleTTSProvider:
    provider = "google"

    def __init__(self, api_key: str = "", model: str = "google-tts-standard", price_per_char: float = 0.000004,
                 languages: tuple[str, ...] = ("English", "Bangla"), voice_type: str = "Standard",
                 timeout: float = 60.0, http=None):
        self._api_key, self.model, self.price = api_key, model, price_per_char
        self.languages, self.voice_type, self.timeout, self._http = tuple(languages), voice_type, timeout, http

    def __repr__(self) -> str:
        return f"GoogleTTSProvider(model={self.model!r})"

    def supports(self, language: str) -> bool:
        return language in self.languages and language in LOCALES

    def estimate_cost(self, characters: int) -> float:
        return round(self.price * int(characters), 6)

    # -- HTTP -----------------------------------------------------------------------------------------------
    def _request(self, method: str, url: str, **kwargs) -> dict:
        if not self._api_key:
            raise ProviderRejected("Voiceover is not set up yet. Ask your administrator.", "google tts key missing",
                                   code="provider_auth")
        http = self._http
        if http is None:
            import requests  # lazy

            http = requests
        try:
            response = http.request(method, url, headers={"X-Goog-Api-Key": self._api_key}, timeout=self.timeout,
                                    allow_redirects=False, **kwargs)
        except Exception as exc:  # noqa: BLE001 - never put the SDK text (it can echo the URL) in a message
            name = type(exc).__name__
            if "Timeout" in name:
                raise Timeout("The voice service took too long. Try again shortly.", name) from None
            raise ProviderUnavailable("The voice service could not be reached. Try again shortly.", name) from None
        if response.status_code != 200:
            error = status_error(response.status_code, f"google tts status={response.status_code}")
            error.message_for_user = error.message_for_user.replace("image", "voice").replace(
                "create that picture. Change the description", "read that script. Change the text")
            raise error
        try:
            return response.json()
        except ValueError:
            raise ProviderUnavailable("The voice service returned something unreadable. Try again.",
                                      "google tts not json") from None

    # -- voices ---------------------------------------------------------------------------------------------
    def voices(self, language: str) -> list[str]:
        """Voice names for the language (Standard or WaveNet according to this model); [] if the list is unavailable."""
        return [v["name"] for v in self.list_voices(language)]

    def list_voices(self, language: str) -> list[dict]:
        if not self.supports(language):
            return []
        data = self._request("GET", VOICES_URL, params={"languageCode": LOCALES[language]})
        wanted = self.voice_type.lower()
        out = []
        for item in data.get("voices") or []:
            name = str(item.get("name") or "")
            if VOICE_NAME.match(name) and wanted in name.lower():
                out.append({"name": name, "gender": str(item.get("ssmlGender") or "").lower(),
                            "sample_rate": int(item.get("naturalSampleRateHertz") or 0)})
        return sorted(out, key=lambda v: v["name"])

    # -- speech ---------------------------------------------------------------------------------------------
    def synthesize(self, text: str, language: str, voice: str | None = None) -> tuple[bytes, dict]:
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_CHARS:
            raise ValidationFailed("The voiceover text is empty or too long.", "tts text length")
        if not self.supports(language):
            raise ValidationFailed(f"Voiceover is not available in {language} yet. Turn the voiceover off or use "
                                   "English.", f"tts language {language!r}")
        locale = LOCALES[language]
        selection = {"languageCode": locale}
        if voice:
            if not VOICE_NAME.match(voice) or not voice.startswith(locale + "-"):
                raise ValidationFailed("That voice is not available for this language.", f"tts voice {voice!r}")
            selection["name"] = voice
        blobs = []
        for part in split_text(text):
            data = self._request("POST", SYNTH_URL, json={
                "input": {"text": part}, "voice": selection,
                "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SAMPLE_RATE}})
            try:
                audio = base64.b64decode(str(data.get("audioContent") or ""), validate=True)
            except ValueError:
                audio = b""
            if not audio:
                raise ProviderUnavailable("The voice service returned no audio. Try again.", "google tts empty audio")
            blobs.append(audio)
        try:
            joined = join_wavs(blobs)
        except (wave.Error, EOFError):
            raise ProviderUnavailable("The voice service returned audio that could not be read. Try again.",
                                      "google tts bad wav") from None
        if len(joined) > MAX_AUDIO_BYTES:
            raise ProviderUnavailable("The voiceover is too long. Shorten the script.", "audio too large")
        return joined, {"format": "wav", "characters": len(text), "provider": self.provider, "model": self.model,
                        "voice": voice or "", "locale": locale}
