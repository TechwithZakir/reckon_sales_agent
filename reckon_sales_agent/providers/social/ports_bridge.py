"""Maps adapter rows to the content studio's typed rows (pure)."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from reckon_sales_agent.content_studio.ports import CommentRow, MetricRow
from reckon_sales_agent.providers.social import types as t

CHANNEL_SLUGS = {"facebook": "Facebook Page", "instagram": "Instagram", "linkedin": "LinkedIn", "x": "X",
                 "tiktok": "TikTok", "youtube_shorts": "YouTube Shorts"}


def epoch(value: str) -> float:
    try:
        text = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", str(value).strip().replace("Z", "+00:00"))  # Python 3.10 wants +00:00
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return 0.0
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()


def to_metric_rows(rows: list[t.InsightRow], channel: str) -> list[MetricRow]:
    """``variant`` holds the platform's post id; the caller maps it to its Content Variant."""
    return [MetricRow(variant=r.post_id, channel=channel, captured_at=epoch(r.captured_at), impressions=r.impressions,
                      reach=r.reach, likes=r.likes, comments=r.comments, shares=r.shares, clicks=r.clicks,
                      saves=r.saves, video_views=r.video_views, source="api") for r in rows]


def to_comment_rows(rows: list[t.CommentRow]) -> list[CommentRow]:
    return [CommentRow(id=c.comment_id, author=c.author, text=c.text, created_at=epoch(c.created_at)) for c in rows]
