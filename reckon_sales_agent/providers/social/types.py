"""Typed values shared by every social adapter (pure)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

METRICS = ("impressions", "reach", "likes", "comments", "shares", "clicks", "saves", "video_views")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def as_int(value) -> int:
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


@dataclass(frozen=True)
class InsightRow:
    """Normalised numbers for one post at one moment. A metric a platform does not report is 0."""

    post_id: str
    captured_at: str
    impressions: int = 0
    reach: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    clicks: int = 0
    saves: int = 0
    video_views: int = 0
    source: str = "api"

    def as_dict(self) -> dict:
        return {"post_id": self.post_id, "captured_at": self.captured_at, "source": self.source,
                **{m: getattr(self, m) for m in METRICS}}


def insight_row(post_id: str, captured_at: str, **metrics) -> InsightRow:
    return InsightRow(str(post_id), captured_at, **{m: as_int(metrics.get(m)) for m in METRICS})


@dataclass(frozen=True)
class CommentRow:
    """A fetched comment. ``text`` is untrusted: wrap it with ``untrusted()`` before any model sees it."""

    comment_id: str
    post_id: str
    text: str
    author: str = ""
    created_at: str = ""


@dataclass(frozen=True)
class PublishResult:
    id: str
    url: str = ""


@dataclass(frozen=True)
class TokenSet:
    access_token: str = field(repr=False)
    refresh_token: str = field(default="", repr=False)
    expires_in: int = 0
    account_hint: str = ""


@dataclass(frozen=True)
class PostStatus:
    """Where a post stands on the platform: ``published``, ``processing``, ``failed`` or ``unknown``."""

    state: str
    detail: str = ""
    post_id: str = ""


@dataclass(frozen=True)
class AccountInfo:
    account_id: str
    name: str
