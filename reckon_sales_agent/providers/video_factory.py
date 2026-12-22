"""Build the adapter for a video-registry entry. Keys come from site config through ``conf_get`` (never logged)."""

from __future__ import annotations

from collections.abc import Callable

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.contracts.providers import ProviderCapability
from reckon_sales_agent.providers.stt_fake import FakeSTTProvider
from reckon_sales_agent.providers.tts_fake import FakeTTSProvider
from reckon_sales_agent.providers.video_fake import FakeVideoProvider
from reckon_sales_agent.providers.video_registry import VideoModelEntry
from reckon_sales_agent.providers.video_unconfigured import UnconfiguredVideoProvider

OPENAI_KEY = "rsa_openai_api_key"


def build_video_provider(entry: VideoModelEntry, conf_get: Callable[[str], str], clip_maker=None,
                         real_media: bool = False, html_clip_maker=None):
    """``clip_maker`` and ``real_media`` (sandbox only, set by the caller) make the fakes produce genuine media."""
    cap, provider, price = entry.capability, entry.spec.provider, entry.unit_price()
    if provider == "fake":
        if cap == ProviderCapability.VIDEO:
            return FakeVideoProvider(entry.spec.model, price, clip_maker=clip_maker)
        if cap == ProviderCapability.TTS:
            return FakeTTSProvider(entry.spec.model, price, entry.languages, real_media=real_media)
        return FakeSTTProvider(entry.spec.model, price, entry.languages)
    if provider == "reckon" and cap == ProviderCapability.VIDEO and entry.spec.model == "html-scenes":
        from reckon_sales_agent.providers.video_html import HtmlSceneVideoProvider
        if html_clip_maker is None:
            return UnconfiguredVideoProvider()
        return HtmlSceneVideoProvider(html_clip_maker, entry.spec.model, price)
    if provider == "openai" and cap == ProviderCapability.TTS:
        from reckon_sales_agent.providers.tts_openai import OpenAITTSProvider
        return OpenAITTSProvider(conf_get(OPENAI_KEY), entry.spec.model, price, tuple(entry.languages))
    if provider == "openai" and cap == ProviderCapability.STT:
        from reckon_sales_agent.providers.stt_openai import OpenAISTTProvider
        return OpenAISTTProvider(conf_get(OPENAI_KEY), entry.spec.model, price, tuple(entry.languages))
    if provider == "google" and cap == ProviderCapability.TTS:
        from reckon_sales_agent.providers.tts_google import CONFIG_KEY, GoogleTTSProvider
        kind = "WaveNet" if "wavenet" in entry.spec.model else "Standard"
        return GoogleTTSProvider(conf_get(CONFIG_KEY), entry.spec.model, price, tuple(entry.languages), kind)
    if provider == "openai" and cap == ProviderCapability.VIDEO:
        from reckon_sales_agent.providers.video_openai import OpenAIVideoProvider
        return OpenAIVideoProvider(conf_get(OPENAI_KEY), entry.spec.model, price)
    if provider == "google" and cap == ProviderCapability.VIDEO:
        from reckon_sales_agent.providers.video_google import CONFIG_KEY as GOOGLE_AI_KEY
        from reckon_sales_agent.providers.video_google import GoogleVideoProvider
        return GoogleVideoProvider(conf_get(GOOGLE_AI_KEY), entry.spec.model, price)
    if cap == ProviderCapability.VIDEO:
        return UnconfiguredVideoProvider()          # a vendor was named in the registry but no adapter exists yet
    raise ValidationFailed("That service is not supported.", f"provider {provider!r} {cap.value}")
