"""Deterministic fakes for tests and the sandbox: no network, same shapes as the real adapters."""

from __future__ import annotations

import zlib

from reckon_sales_agent.providers.social.base import ChannelAdapter
from reckon_sales_agent.providers.social.errors import ChannelError
from reckon_sales_agent.providers.social.http import Reply
from reckon_sales_agent.providers.social.registry import CHANNELS
from reckon_sales_agent.providers.social.types import (
    AccountInfo,
    CommentRow,
    PublishResult,
    TokenSet,
    insight_row,
)


class FakeTransport:
    """Plays queued ``Reply`` objects in order and records every request (token headers included, for assertions)."""

    def __init__(self, *replies: Reply):
        self.replies, self.calls = list(replies), []

    def send(self, method, url, **kw):
        self.calls.append((method, url, kw))
        if not self.replies:
            raise AssertionError(f"unexpected request {method} {url}")
        return self.replies.pop(0)


def numbers_for(post_id: str) -> dict:
    """Stable made-up numbers for a post id (same id, same numbers)."""
    seed = zlib.crc32(str(post_id).encode())
    views = 500 + seed % 5000
    return {"impressions": views, "reach": views * 7 // 10, "likes": views // 20, "comments": views // 200,
            "shares": views // 300, "clicks": views // 50, "saves": views // 100, "video_views": views // 2}


class FakeChannel(ChannelAdapter):
    """Works like any adapter for ``platform``; ``fail_with`` makes every call raise that ``ChannelError``."""

    def __init__(self, platform: str = "Facebook Page", fail_with: ChannelError | None = None,
                 comments: list[str] | None = None):
        super().__init__("fake-account", "fake-token")
        cls = CHANNELS[platform]
        self.platform, self.slug, self.publish_capability = platform, cls.slug, cls.publish_capability
        self.fail_with, self._comments, self.published = fail_with, comments or [], []

    def _maybe_fail(self):
        if self.fail_with:
            raise self.fail_with

    def check_account(self):
        self._maybe_fail()
        return f"Fake {self.platform}"

    def publish(self, text, **kw):
        self._maybe_fail()
        if self.publish_capability != "api":
            return super().publish(text, **kw)
        self.published.append(text)
        return PublishResult(f"fake-{len(self.published)}", f"https://example.invalid/{self.slug}/{len(self.published)}")

    def fetch_insights(self, post_ids, now=None):
        self._maybe_fail()
        stamp = self.stamp(now or "2026-01-01T00:00:00+00:00")
        return [insight_row(p, stamp, **numbers_for(p)) for p in post_ids]

    def fetch_comments(self, post_id, limit=25):
        self._maybe_fail()
        return [CommentRow(f"c{i}", str(post_id), t, "someone", "2026-01-01T00:00:00+00:00")
                for i, t in enumerate(self._comments[:limit])]

    def refresh_token(self, refresh_token, client_id, client_secret):
        self._maybe_fail()
        return TokenSet("fake-new-token", refresh_token or "fake-refresh", 3600)

    def identify(self, token):
        return [AccountInfo("fake-account", f"Fake {self.platform}")]
