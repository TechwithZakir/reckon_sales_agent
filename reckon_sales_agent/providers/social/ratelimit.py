"""Per-channel limits the callers count against (pure; the caller keeps the counters, adapters never touch the database).

Numbers are the documented defaults on the date in ``docs/content-agent/channels.md``; each platform can change them.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from reckon_sales_agent.providers.social.errors import ChannelError

# Posts per rolling day through the API. None: the platform publishes no fixed number, it answers 429 when it is time.
DAILY_POST_CAP = {"Facebook Page": None, "Instagram": 100, "LinkedIn": None, "X": 17, "TikTok": 15, "YouTube Shorts": 6}
YOUTUBE_DAILY_UNITS = 10_000
YOUTUBE_UPLOAD_UNITS = 1_600
YOUTUBE_READ_UNITS = 1


def posts_left(platform: str, posts_today: int, cap: int | None = None) -> int | None:
    cap = DAILY_POST_CAP.get(platform) if cap is None else cap
    return None if cap is None else max(0, cap - max(0, posts_today))


def youtube_uploads_left(units_used: int, daily_units: int = YOUTUBE_DAILY_UNITS) -> int:
    return max(0, (daily_units - max(0, units_used)) // YOUTUBE_UPLOAD_UNITS)


def may_post(platform: str, posts_today: int, cap: int | None = None) -> tuple[bool, str]:
    left = posts_left(platform, posts_today, cap)
    if left == 0:
        return False, f"The daily limit for {platform} is reached. It will go out after the limit resets."
    return True, ""


def backoff_seconds(attempt: int, base: int = 60, cap: int = 3600) -> int:
    return min(cap, base * (2 ** max(0, attempt - 1)))


def next_attempt(error: ChannelError, attempt: int = 1, now: datetime | None = None) -> datetime | None:
    """When to try again, or None when waiting will not help (reconnect, permission, review, paid, content)."""
    if error.kind not in ("rate", "quota", "unavailable"):
        return None
    now = now or datetime.now(timezone.utc)
    return now + timedelta(seconds=error.retry_after or backoff_seconds(attempt))
