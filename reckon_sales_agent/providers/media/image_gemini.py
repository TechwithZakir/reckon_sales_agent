"""Gemini image adapter. ``google-genai`` is imported lazily, only in this file. Key: site config ``rsa_gemini_api_key``.

Verified against google-genai 3.8: ``client.models.generate_content(model, contents, config)`` with
``GenerateContentConfig(response_modalities=["IMAGE"], image_config=ImageConfig(aspect_ratio=...))``. Images are in
``candidates[i].content.parts[j].inline_data.data`` (bytes) with ``mime_type``; ``candidates``/``content``/``parts``
can each be None (blocked or text-only answers). ``HttpOptions.timeout`` is in milliseconds.
"""

from __future__ import annotations

from reckon_sales_agent.contracts.errors import ProviderRejected, ProviderUnavailable
from reckon_sales_agent.contracts.providers import CostEstimate
from reckon_sales_agent.providers.media.base import (
    ImageResult,
    ImageUsage,
    check_inputs,
    sniff_mime,
    translate_sdk_error,
)

CONFIG_KEY = "rsa_gemini_api_key"
ASPECTS = {"1:1": "1:1", "4:5": "4:5", "9:16": "9:16", "16:9": "16:9", "1.91:1": "16:9"}
DEFAULT_TIMEOUT = 120.0
ALLOWED_MIME = {"image/png", "image/jpeg", "image/webp"}


class GeminiImageProvider:
    provider = "gemini"

    def __init__(self, api_key: str = "", model: str = "gemini-2.5-flash-image", price_per_image: float = 0.04,
                 timeout: float = DEFAULT_TIMEOUT, client=None):
        self._api_key, self.model, self.price = api_key, model, price_per_image
        self.timeout, self._client = timeout, client

    def __repr__(self) -> str:
        return f"GeminiImageProvider(model={self.model!r})"

    def _get_client(self):
        if self._client is None:
            if not self._api_key:
                raise ProviderRejected("Image creation is not set up yet. Ask your administrator.",
                                       "gemini key missing", code="provider_auth")
            from google import genai  # lazy
            from google.genai import types

            self._client = genai.Client(api_key=self._api_key,
                                        http_options=types.HttpOptions(timeout=int(self.timeout * 1000)))
        return self._client

    def generate(self, prompt: str, aspect_ratio: str, reference_bytes: list[bytes]) -> ImageResult:
        check_inputs(prompt, aspect_ratio, reference_bytes)
        client = self._get_client()
        try:
            from google.genai import types

            contents = [prompt] + [types.Part.from_bytes(data=blob, mime_type=sniff_mime(blob)) for blob in reference_bytes]
            config = types.GenerateContentConfig(
                response_modalities=["IMAGE"], image_config=types.ImageConfig(aspect_ratio=ASPECTS[aspect_ratio]))
            response = client.models.generate_content(model=self.model, contents=contents, config=config)
        except Exception as exc:  # noqa: BLE001
            raise translate_sdk_error(exc) from None
        return self._result(response)

    def _result(self, response) -> ImageResult:
        feedback = getattr(response, "prompt_feedback", None)
        if feedback is not None and getattr(feedback, "block_reason", None):
            raise ProviderRejected("The image service declined that description. Change it and try again.",
                                   "prompt blocked")
        for candidate in getattr(response, "candidates", None) or []:
            content = getattr(candidate, "content", None)
            for part in getattr(content, "parts", None) or []:
                blob = getattr(part, "inline_data", None)
                data = getattr(blob, "data", None) if blob is not None else None
                if isinstance(data, (bytes, bytearray)) and data:
                    mime = getattr(blob, "mime_type", None) or "image/png"
                    if mime not in ALLOWED_MIME:
                        raise ProviderUnavailable("The image service returned an unsupported file.", f"mime {mime[:40]}")
                    meta = getattr(response, "usage_metadata", None)
                    usage = ImageUsage(images=1, input_tokens=int(getattr(meta, "prompt_token_count", 0) or 0),
                                       output_tokens=int(getattr(meta, "candidates_token_count", 0) or 0))
                    return ImageResult(bytes(data), mime, usage, self.provider, self.model)
        raise ProviderRejected("The image service did not return a picture. Change the description and try again.",
                               "no image part in response")

    def estimate_cost(self, aspect_ratio: str, reference_count: int = 0) -> CostEstimate:
        return CostEstimate(amount=self.price, basis="1 image, flat registry price")
