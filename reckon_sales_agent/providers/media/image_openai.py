"""OpenAI image adapter. The ``openai`` SDK is imported lazily, only in this file. Key: site config ``rsa_openai_api_key``.

Verified against openai 3.68: ``client.images.generate(model, prompt, size, n, output_format, timeout)`` and
``client.images.edit(image=[(name, bytes, mime)], prompt, size, n, input_fidelity, timeout)`` return ``ImagesResponse`` with ``data[i].b64_json``
(may be None) and ``usage`` (``input_tokens`` / ``output_tokens``, may be None). URLs are never fetched.
"""

from __future__ import annotations

import base64

from reckon_sales_agent.contracts.errors import ProviderRejected, ProviderUnavailable
from reckon_sales_agent.contracts.providers import CostEstimate
from reckon_sales_agent.providers.media.base import (
    ImageResult,
    ImageUsage,
    check_inputs,
    sniff_extension,
    sniff_mime,
    translate_sdk_error,
)

CONFIG_KEY = "rsa_openai_api_key"
# The three native sizes. Ratios are approximate: the quality check reports the difference and the resizer fits it.
SIZES = {"1:1": "1024x1024", "4:5": "1024x1536", "9:16": "1024x1536", "16:9": "1536x1024", "1.91:1": "1536x1024"}
DEFAULT_TIMEOUT = 120.0
# OpenAI prices these models per token (gpt-image-2.6-flare: $8 per 1M image input tokens, $30 per 1M image output tokens,
# developers.openai.com model page, read 2026-12-15). The registry keeps a flat planning price per picture for the
# budget; the real token counts are returned in ``ImageUsage``. gpt-image-1 and gpt-image-1.5 were shut down on
# 2026-10-23 and 2026-12-01; gpt-image-2 ends 2027-02-10. The sunburst price is an UNVERIFIED planning estimate.


class OpenAIImageProvider:
    provider = "openai"

    def __init__(self, api_key: str = "", model: str = "gpt-image-2.6-flare", price_per_image: float = 0.05,
                 timeout: float = DEFAULT_TIMEOUT, client=None):
        self._api_key, self.model, self.price = api_key, model, price_per_image
        self.timeout, self._client = timeout, client

    def __repr__(self) -> str:              # never show the key in logs or tracebacks
        return f"OpenAIImageProvider(model={self.model!r})"

    def _get_client(self):
        if self._client is None:
            if not self._api_key:
                raise ProviderRejected("Image creation is not set up yet. Ask your administrator.",
                                       "openai key missing", code="provider_auth")
            import openai  # lazy: the SDK is only needed when a real call is made

            self._client = openai.OpenAI(api_key=self._api_key, timeout=self.timeout, max_retries=0)
        return self._client

    def generate(self, prompt: str, aspect_ratio: str, reference_bytes: list[bytes]) -> ImageResult:
        check_inputs(prompt, aspect_ratio, reference_bytes)
        client = self._get_client()
        size = SIZES[aspect_ratio]
        try:
            if reference_bytes:
                files = [(f"reference{i}.{sniff_extension(blob)}", blob, sniff_mime(blob))
                         for i, blob in enumerate(reference_bytes)]
                # input_fidelity="high" keeps the details of the supplied product photographs and logos (gpt-image models)
                response = client.images.edit(model=self.model, image=files, prompt=prompt, size=size, n=1,
                                              input_fidelity="high", timeout=self.timeout)
            else:
                response = client.images.generate(model=self.model, prompt=prompt, size=size, n=1,
                                                  output_format="png", timeout=self.timeout)
        except Exception as exc:  # noqa: BLE001 - translated to a typed error, never re-raised raw
            raise translate_sdk_error(exc) from None
        return self._result(response)

    def _result(self, response) -> ImageResult:
        items = getattr(response, "data", None) or []
        b64 = getattr(items[0], "b64_json", None) if items else None
        if not b64:
            raise ProviderUnavailable("The image service returned no picture. Try again.", "no b64_json in response")
        try:
            data = base64.b64decode(b64, validate=True)
        except ValueError:
            raise ProviderUnavailable("The image service returned a damaged picture. Try again.",
                                      "invalid base64") from None
        usage = getattr(response, "usage", None)
        return ImageResult(data, "image/png",
                           ImageUsage(images=1, input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
                                      output_tokens=int(getattr(usage, "output_tokens", 0) or 0)),
                           self.provider, self.model)

    def estimate_cost(self, aspect_ratio: str, reference_count: int = 0) -> CostEstimate:
        return CostEstimate(amount=self.price, basis=f"1 image, flat registry price ({SIZES.get(aspect_ratio, '?')})")
