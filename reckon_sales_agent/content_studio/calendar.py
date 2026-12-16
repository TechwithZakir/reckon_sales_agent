"""Time handling and the content calendar. Pure: no Frappe.

Times are stored and exchanged in UTC (``2026-12-20T09:30:00Z``). A time sent with no offset is read in the Company time
zone (default Asia/Dhaka). The calendar merges new Content Items with the old Sales Social Posts, which stay read-only.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
from typing import Protocol

from reckon_sales_agent.content_studio import channel_rules as cr
from reckon_sales_agent.content_studio.workflow import ContentError

DEFAULT_TZ = "Asia/Dhaka"
MIN_AHEAD = 60                   # seconds: a post cannot be scheduled for "right now"
MAX_AHEAD = 90 * 86400           # the publishing service's own limit
MAX_RANGE = 62 * 86400
_FIXED = {"Asia/Dhaka": 6.0, "UTC": 0.0, "Asia/Kolkata": 5.5, "Asia/Karachi": 5.0, "Asia/Dubai": 4.0,
          "Asia/Singapore": 8.0, "Asia/Kuala_Lumpur": 8.0}
CALENDAR_STATUS_SKIP = frozenset({"Cancelled"})
RESCHEDULABLE = frozenset({"Draft", "Pending Approval", "Approved", "Scheduled", "Failed"})


def zone(name: str | None) -> tzinfo:
    name = name or DEFAULT_TZ
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception:  # noqa: BLE001 - no tz database on this machine: use the fixed offset of the common zones
        return timezone(timedelta(hours=_FIXED.get(name, _FIXED[DEFAULT_TZ])))


def to_epoch(value) -> float:
    """Epoch seconds from a number, a datetime or ISO text (a time without an offset is taken as UTC)."""
    if not value:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00").replace(" ", "T", 1))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def iso(epoch) -> str | None:
    if not epoch:
        return None
    epoch = to_epoch(epoch)
    return datetime.fromtimestamp(float(epoch), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value, tz_name: str | None = None) -> float:
    """ISO 8601 text, a date, or epoch seconds to epoch seconds. No offset = the Company time zone."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value or "").strip()
    if not text:
        raise ContentError("Choose a date and time.", "content_time_invalid")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        raise ContentError("Choose a valid date and time.", "content_time_invalid", f"bad time {text[:40]!r}") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=zone(tz_name))
    return parsed.timestamp()


def parse_future(value, tz_name: str | None, now: float) -> float:
    """A time at least a minute ahead and within 90 days."""
    when = parse_time(value, tz_name)
    if when < now + MIN_AHEAD:
        raise ContentError("Choose a date and time in the future.", "content_time_past")
    if when > now + MAX_AHEAD:
        raise ContentError("Choose a date and time within the next 90 days.", "content_time_far")
    return when


class LegacyPosts(Protocol):
    def between(self, company: str, start: float, end: float) -> list[dict]:
        """Old Sales Social Posts: ``{name, title, status, scheduled_at, campaign, content, targets:[{platform, account_label}]}``
        with ``scheduled_at`` as epoch. Posts that belong to a Content Item must be left out."""


_PLATFORM_CHANNEL = {"Facebook Page": "facebook", "Instagram": "instagram", "LinkedIn": "linkedin"}


def _preview(text: str, n: int = 140) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def build_calendar(repo, legacy: LegacyPosts | None, company: str, start: float, end: float, channel: str = "",
                   campaign: str = "", tz_name: str = DEFAULT_TZ, account_labels: dict | None = None) -> dict:
    if end <= start:
        raise ContentError("The end of the range must be after its start.", "content_time_invalid")
    if end - start > MAX_RANGE:
        raise ContentError("Choose a range of up to two months.", "content_range_too_long")
    if channel:
        cr.rule(channel)
    entries: list[dict] = []
    for item, variants in repo.calendar_rows(company, start, end):
        if item["status"] in CALENDAR_STATUS_SKIP or (campaign and item.get("campaign") != campaign):
            continue
        can_move = item["status"] in RESCHEDULABLE
        rows = variants or [None]
        for v in rows:
            if v is None:
                when, kind, ch = item.get("planned_at") or 0, "planned", ""
            else:
                ch = v["channel"]
                when, kind = (v.get("scheduled_for") or 0, "scheduled") if v.get("scheduled_for") \
                    else (item.get("planned_at") or 0, "planned")
            if not (start <= when < end) or (channel and ch != channel):
                continue
            entries.append({
                "kind": "item", "item": item["name"], "title": item["title"], "channel": ch,
                "channel_label": cr.RULES[ch].label if ch in cr.RULES else "No channel yet", "status": (v or item)["status"],
                "when": iso(when), "when_kind": kind, "campaign": item.get("campaign") or "",
                "account_label": (account_labels or {}).get((v or {}).get("account"), ""), "caption_preview": _preview((v or {}).get("caption", "")),
                "media_count": len((v or {}).get("media") or []), "legacy": False, "can_reschedule": can_move,
                "revision": int(item.get("revision") or 0), "modified": iso(item.get("modified"))})
    if legacy is not None:
        for post in legacy.between(company, start, end):
            if campaign and post.get("campaign") != campaign:
                continue
            when = post.get("scheduled_at") or 0
            for target in post.get("targets") or [{"platform": "", "account_label": ""}]:
                ch = _PLATFORM_CHANNEL.get(target.get("platform") or "", "")
                if channel and ch != channel:
                    continue
                entries.append({
                    "kind": "legacy", "item": post["name"], "title": post.get("title") or "", "channel": ch,
                    "channel_label": cr.RULES[ch].label if ch else (target.get("platform") or ""),
                    "status": post.get("status") or "", "when": iso(when), "when_kind": "scheduled",
                    "campaign": post.get("campaign") or "", "account_label": target.get("account_label") or "",
                    "caption_preview": _preview(post.get("content") or ""), "media_count": 0, "legacy": True,
                    "can_reschedule": False})
    entries.sort(key=lambda e: (e["when"] or "", e["item"], e["channel"]))
    return {"start": iso(start), "end": iso(end), "timezone": tz_name, "entries": entries}
