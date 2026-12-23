"""Google video adapter (Gemini API, model ``gemini-omni-1.2-flash``), REST, no SDK. Key: ``rsa_google_ai_api_key``.

Why not Veo: Google shut the Veo 3.1 preview ids on the Gemini API on 2026-10-22 and names ``gemini-omni-1.2-flash`` as
the replacement. The GA Veo 3.1 models (``veo-3.1-generate-001`` and fast) exist only on Vertex AI (us-central1, a Google
Cloud project and service account, results in a storage bucket). That is a heavier set-up, so it is NOT built; this
adapter uses the one Gemini API key. Nothing here has been run against the real service yet (fakes only).

Shapes read from Google's own pages (aistudio.google.com/docs/omni and /docs/pricing, 2026-12-16):
* ``POST https://generativelanguage.googleapis.com/v1beta/interactions`` with header ``x-goog-api-key`` and
  ``{"model", "input": [{"type": "text", "text": ...}, {"type": "image", "data": <base64>, "mime_type": ...}],
  "response_format": {"type": "video", "aspect_ratio": "9:16"|"16:9", "duration": "8s" (3s-15s), "resolution":
  "360p"|"720p"|"1080p"|"4k", "delivery": "uri"}}``. Up to 6 reference images. Square (1:1) is not offered.
* The call is synchronous. Inline answers carry ``steps[].content[]`` items ``{"type": "video", "mime_type":
  "video/mp4", "data": <base64>}``; with ``delivery: "uri"`` (advised above 4 MB) the item carries ``uri``
  (``https://generativelanguage.googleapis.com/v1beta/files/<id>:download?alt=media``); ``GET .../v1beta/files/<id>``
  shows ``state`` PROCESSING, ACTIVE or FAILED.
* Price: $12 per 1M video output tokens, 5,792 tokens a second at 720p: about $0.07 a second (360p $0.023, 1080p $0.104,
  4K $0.209). Paid tier only. Prompts are English-evaluated only; Bangla results can vary.
NOT verified: safety-block error shape, retention on Google's servers, and the real behaviour of the download header.
Prompts, images and the key never go into error text.
"""

from __future__ import annotations

import base64
import re
import time
from collections.abc import Callable

from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.providers.media.base import status_error

CONFIG_KEY = "rsa_google_ai_api_key"
MODEL = "gemini-omni-1.2-flash"
HOST = "https://generativelanguage.googleapis.com/"
INTERACTIONS_URL = HOST + "v1beta/interactions"
FILES_URL = HOST + "v1beta/files/"
ASPECTS = ("9:16", "16:9")
MIN_SECONDS, MAX_SECONDS, MAX_REFERENCES = 3, 15, 6
RESOLUTION_BY_TIER = {"economy": "360p", "standard": "720p", "premium": "1080p"}
PRICE_PER_SECOND = {"360p": 0.023, "720p": 0.07, "1080p": 0.104}
MAX_CLIP_BYTES = 200 * 1024 * 1024
NOT_READY = "Video is ready when a Google key is added. Ask your administrator."


def key_is_set(conf_get: Callable[[str], str]) -> bool:
    return bool(str(conf_get(CONFIG_KEY) or "").strip())


def readiness(conf_get: Callable[[str], str]) -> dict:
    """Plain-language state for the screens: ``{"ready": bool, "message": str}``."""
    if key_is_set(conf_get):
        return {"ready": True, "message": "Video is ready."}
    return {"ready": False, "message": "Video is ready when a Google key is added."}


def _image_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


class GoogleVideoProvider:
    provider = "google"

    def __init__(self, api_key: str = "", model: str = MODEL, price_per_second: float = 0.07, http=None,
                 timeout: float = 300.0, poll_seconds: float = 5.0, max_wait_seconds: float = 600.0,
                 sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.monotonic):
        self._api_key, self.model, self.price, self._http = api_key, model, price_per_second, http
        self.timeout, self.poll_seconds, self.max_wait, self._sleep, self._now = (
            timeout, poll_seconds, max_wait_seconds, sleep, now)

    def __repr__(self) -> str:
        return f"GoogleVideoProvider(model={self.model!r})"

    def estimate_cost(self, seconds: float, aspect_ratio: str, tier: str) -> float:
        rate = PRICE_PER_SECOND[RESOLUTION_BY_TIER.get(tier, "720p")]
        return round(rate * self._length(seconds), 6)

    @staticmethod
    def _length(seconds: float) -> int:
        whole = -(-float(seconds) // 1)                 # round up: the pipeline trims the clip to the plan
        return int(min(max(whole, MIN_SECONDS), MAX_SECONDS))

    # -- HTTP -----------------------------------------------------------------------------------------------
    def _send(self, method: str, url: str, **kwargs):
        if not self._api_key:
            raise ProviderRejected(NOT_READY, "google ai key missing", code="provider_not_configured")
        if not url.startswith(HOST):                                       # never send the key to another host
            raise ProviderUnavailable("The video service returned an unexpected address. Try again.", "foreign url")
        http = self._http
        if http is None:
            import requests  # lazy

            http = requests
        try:
            response = http.request(method, url, headers={"x-goog-api-key": self._api_key}, timeout=self.timeout,
                                    allow_redirects=False, **kwargs)
        except Exception as exc:  # noqa: BLE001 - SDK text can echo the URL
            if "Timeout" in type(exc).__name__:
                raise Timeout("The video service took too long. Try again shortly.", type(exc).__name__) from None
            raise ProviderUnavailable("The video service could not be reached. Try again shortly.",
                                      type(exc).__name__) from None
        if response.status_code != 200:
            error = status_error(response.status_code, f"google video status={response.status_code}")
            error.message_for_user = (error.message_for_user.replace("image service", "video service")
                                      .replace("create that picture", "create this scene"))
            raise error
        return response

    def _json(self, method: str, url: str, **kwargs) -> dict:
        try:
            data = self._send(method, url, **kwargs).json()
        except ValueError:
            raise ProviderUnavailable("The video service returned something unreadable. Try again.",
                                      "google video not json") from None
        return data if isinstance(data, dict) else {}

    # -- one scene ------------------------------------------------------------------------------------------
    def generate_scene(self, prompt: str, seconds: float, aspect_ratio: str,
                       reference_bytes: list[bytes]) -> tuple[bytes, dict]:
        if not isinstance(prompt, str) or not prompt.strip() or float(seconds) <= 0:
            raise ValidationFailed("The scene description is not valid.", "google video input")
        if aspect_ratio not in ASPECTS:
            raise ValidationFailed("This video service only makes tall (9:16) and wide (16:9) videos.", f"video aspect {aspect_ratio!r}")
        if not self._api_key:
            raise ProviderRejected(NOT_READY, "google ai key missing", code="provider_not_configured")
        items: list[dict] = [{"type": "text", "text": prompt}]
        for blob in list(reference_bytes)[:MAX_REFERENCES]:
            mime = _image_type(blob)
            if mime is None:
                raise ValidationFailed("A reference picture is not a PNG or JPEG file.", "google video reference type")
            items.append({"type": "image", "data": base64.b64encode(blob).decode("ascii"), "mime_type": mime})
        length, resolution = self._length(seconds), RESOLUTION_BY_TIER["standard"]
        body = {"model": self.model, "input": items,
                "response_format": {"type": "video", "aspect_ratio": aspect_ratio, "duration": f"{length}s",
                                    "resolution": resolution, "delivery": "uri"}}
        answer = self._json("POST", INTERACTIONS_URL, json=body)
        data = self._clip_from(answer)
        return data, {"provider": self.provider, "model": self.model, "seconds": length, "resolution": resolution}

    def _clip_from(self, answer: dict) -> bytes:
        video = None
        for step in answer.get("steps") or []:
            for item in (step.get("content") if isinstance(step, dict) else None) or []:
                if isinstance(item, dict) and item.get("type") == "video":
                    video = item
        if video is None:
            raise ProviderRejected("The video service did not make this scene. Change the description and try again.",
                                   "google video no output")
        if video.get("data"):
            try:
                clip = base64.b64decode(str(video["data"]), validate=True)
            except ValueError:
                clip = b""
        elif video.get("uri"):
            clip = self._download(str(video["uri"]))
        else:
            clip = b""
        if not clip or len(clip) > MAX_CLIP_BYTES:
            raise ProviderUnavailable("The video service did not return a usable scene. Try again.", "google bad clip")
        return clip

    def _download(self, uri: str) -> bytes:
        match = re.match(re.escape(FILES_URL) + r"([A-Za-z0-9_\-]{1,128})(?::download)?(?:\?|$)", uri)
        if not match:
            raise ProviderUnavailable("The video service returned an unexpected address. Try again.", "bad file uri")
        file_id, started = match.group(1), self._now()
        while True:
            state = str(self._json("GET", FILES_URL + file_id).get("state") or "ACTIVE").upper()
            if state == "ACTIVE":
                break
            if state == "FAILED":
                raise ProviderRejected("The video service could not finish this scene. Change the description and "
                                       "try again.", "google file failed")
            if self._now() - started > self.max_wait:
                raise Timeout("The video service took too long. Try again shortly.", "google file poll timeout")
            self._sleep(self.poll_seconds)
        return self._send("GET", f"{FILES_URL}{file_id}:download?alt=media").content
