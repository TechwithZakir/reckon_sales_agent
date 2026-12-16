"""Which adapter serves which Sales Social Account platform, and what each can do (pure)."""

from __future__ import annotations

from reckon_sales_agent.providers.social.linkedin import LinkedInAdapter
from reckon_sales_agent.providers.social.meta import FacebookAdapter, InstagramAdapter
from reckon_sales_agent.providers.social.tiktok import TikTokAdapter
from reckon_sales_agent.providers.social.x import XAdapter
from reckon_sales_agent.providers.social.youtube import YouTubeAdapter

CHANNELS = {
    "Facebook Page": FacebookAdapter, "Instagram": InstagramAdapter, "LinkedIn": LinkedInAdapter,
    "LinkedIn Lead Gen": LinkedInAdapter, "X": XAdapter, "TikTok": TikTokAdapter, "YouTube Shorts": YouTubeAdapter,
}
# Platforms with no adapter at all: no official posting API.
NO_API = {"WhatsApp Status": "WhatsApp has no official way to post a Status. Please post it by hand."}


def adapter_for(platform: str, account_id: str, token: str, *, transport=None, meta_version: str = "v23.0",
                linkedin_version: str = "202509", allow_publish: bool = False):
    cls = CHANNELS.get(platform)
    if cls is None:
        raise KeyError(platform)
    if cls in (FacebookAdapter, InstagramAdapter):
        return cls(account_id, token, transport, version=meta_version)
    if cls is LinkedInAdapter:
        return cls(account_id, token, transport, version=linkedin_version, allow_publish=allow_publish)
    return cls(account_id, token, transport, allow_publish=allow_publish)


def slug_for(platform: str) -> str:
    cls = CHANNELS.get(platform)
    return cls.slug if cls else ""


def publish_switches(conf) -> dict[str, bool]:
    """Owner switches (site config ``rsa_social_publish_<slug>``) for the channels that stay by hand until approval."""
    return {cls.slug: bool(conf.get(f"rsa_social_publish_{cls.slug}"))
            for cls in CHANNELS.values() if cls.platform in ("X", "TikTok", "YouTube Shorts")}
