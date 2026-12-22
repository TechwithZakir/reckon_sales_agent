"""Build the adapter for a registry entry. Keys come from site config through ``conf_get`` (never logged)."""

from __future__ import annotations

from collections.abc import Callable

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.providers.media.fake import FakeImageProvider
from reckon_sales_agent.providers.media.registry import ImageModelEntry


def build_image_provider(entry: ImageModelEntry, conf_get: Callable[[str], str]):
    price = entry.price_per_image()
    provider = entry.spec.provider
    if provider == "openai":
        from reckon_sales_agent.providers.media.image_openai import CONFIG_KEY, OpenAIImageProvider
        return OpenAIImageProvider(conf_get(CONFIG_KEY), entry.spec.model, price)
    if provider == "gemini":
        from reckon_sales_agent.providers.media.image_gemini import CONFIG_KEY, GeminiImageProvider
        return GeminiImageProvider(conf_get(CONFIG_KEY), entry.spec.model, price)
    if provider == "anthropic":
        from reckon_sales_agent.providers.media.image_claude_svg import ClaudeSvgImageProvider
        return ClaudeSvgImageProvider(entry.spec.model, price)     # no key here: the Company's own AI draws it (see media service)
    if provider == "fake":
        return FakeImageProvider(entry.spec.model, price)
    raise ValidationFailed("That image service is not supported.", f"provider {provider!r}")
