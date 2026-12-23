"""OpenAI video adapter (``client.videos``): written against the real SDK shapes, but NOT usable today.

The installed ``openai`` SDK (3.68) exposes ``client.videos`` -- ``create(prompt, model, seconds, size, input_reference)``,
``retrieve(video_id)``, ``download_content(video_id)`` -- and marks every call deprecated. OpenAI's own pages
(developers.openai.com video-generation guide and deprecations list, read 2026-12-13) say the Sora 2 models and the
Videos API were shut down on 2026-09-24 and name no replacement. So this adapter is NOT seeded in the registry; a call
against the shut-down API ends in the plain "not set up" error. It stays as the typed skeleton for the vendor the owner
chooses next (replace the three SDK calls, keep the polling, validation and error mapping).

SDK facts used: ``seconds`` is the string ``"4" | "8" | "12"``; ``size`` is ``720x1280 | 1280x720 | 1024x1792 | 1792x1024``;
a ``Video`` has ``id``, ``status`` (``queued | in_progress | completed | failed``), ``progress``, ``error.message``.
Prompts and the key never go into error text.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.providers.media.base import translate_sdk_error

CONFIG_KEY = "rsa_openai_api_key"
SIZES = {"9:16": "720x1280", "16:9": "1280x720"}          # 1:1 has no size in this API
SECONDS = (4, 8, 12)
MAX_CLIP_BYTES = 80 * 1024 * 1024


class OpenAIVideoProvider:
    provider = "openai"

    def __init__(self, api_key: str = "", model: str = "sora-2", price_per_second: float = 0.0, client=None,
                 poll_seconds: float = 5.0, max_wait_seconds: float = 600.0,
                 sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.monotonic):
        self._api_key, self.model, self.price, self._client = api_key, model, price_per_second, client
        self.poll_seconds, self.max_wait, self._sleep, self._now = poll_seconds, max_wait_seconds, sleep, now

    def __repr__(self) -> str:
        return f"OpenAIVideoProvider(model={self.model!r})"

    def estimate_cost(self, seconds: float, aspect_ratio: str, tier: str) -> float:
        return round(self.price * float(seconds), 6)

    def _get_client(self):
        if self._client is None:
            if not self._api_key:
                raise ProviderRejected("Video creation is not set up yet. Ask your administrator.",
                                       "openai key missing", code="provider_not_configured")
            import openai  # lazy

            if not hasattr(openai.OpenAI, "videos"):
                raise ProviderRejected("Video creation is not set up yet. Ask your administrator.",
                                       "sdk has no videos", code="provider_not_configured")
            self._client = openai.OpenAI(api_key=self._api_key, max_retries=0, timeout=120.0)
        return self._client

    def generate_scene(self, prompt: str, seconds: float, aspect_ratio: str, reference_bytes: list[bytes]) -> tuple[bytes, dict]:
        size = SIZES.get(aspect_ratio)
        if size is None:
            raise ValidationFailed("This video service only makes tall (9:16) and wide (16:9) videos.", f"video aspect {aspect_ratio!r}")
        length = next((s for s in SECONDS if s >= float(seconds)), SECONDS[-1])     # the pipeline trims to the plan
        client = self._get_client()
        try:
            video = client.videos.create(prompt=prompt, model=self.model, seconds=str(length), size=size)
            started = self._now()
            while video.status in ("queued", "in_progress"):
                if self._now() - started > self.max_wait:
                    raise Timeout("The video service took too long. Try again shortly.", "video poll timeout")
                self._sleep(self.poll_seconds)
                video = client.videos.retrieve(video.id)
            if video.status != "completed":
                raise ProviderRejected("The video service could not create this scene. Change the description and "
                                       "try again.", f"video status={video.status}")
            body = client.videos.download_content(video.id)
            data = body.content if hasattr(body, "content") else body.read()
        except (ProviderRejected, ProviderUnavailable, Timeout):
            raise
        except Exception as exc:  # noqa: BLE001
            error = translate_sdk_error(exc)
            error.message_for_user = error.message_for_user.replace("image service", "video service").replace(
                "create that picture", "create this scene")
            raise error from None
        if not isinstance(data, bytes | bytearray) or not data or len(data) > MAX_CLIP_BYTES:
            raise ProviderUnavailable("The video service did not return a usable scene. Try again.", "bad clip")
        return bytes(data), {"provider": self.provider, "model": self.model, "seconds": length}
