"""Media autopilot rules (pure: no Frappe, no network). The orchestration is in ``autopilot.py``."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media.brand import BrandRules, banned_claims_in

DEFAULT_TIME_ZONE = "Asia/Dhaka"
DEFAULT_POST_TIME = "10:00"
MAX_POSTS_PER_DAY = 3
SLOT_GAP_HOURS = 3                 # posts of one day are this far apart, starting at the post time
LEAD_SECONDS = 3 * 3600            # pictures are made this long before the post time, so a person has time to look
GRACE_SECONDS = 3 * 3600           # a slot this late (scheduler was down) is still made; later it is left out
EXPIRE_SECONDS = 48 * 3600         # an item nobody finished this long after its post time is closed
MAX_TOPICS = 30
LANGUAGES = ("English", "Bangla")
SHAPES = ("1:1", "4:5", "9:16", "16:9", "1.91:1")
CHANNEL_FIELDS = (("Facebook Page", "facebook_account", "facebook_publication"),
                  ("LinkedIn", "linkedin_account", "linkedin_publication"))

OPEN_STATUSES = ("new", "generating", "waiting_approval", "saving", "waiting_post_approval", "posting")
DONE_STATUSES = ("posted", "failed", "skipped", "stopped")
ITEM_STATUSES = OPEN_STATUSES + DONE_STATUSES
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(?::\d\d(?:\.\d+)?)?$")


def parse_time(value: Any) -> tuple[int, int]:
    match = _TIME.match(str(value or "").strip())
    if not match:
        raise ValidationFailed("Write the post time as hours and minutes, for example 10:00.", f"time {value!r}")
    return int(match[1]), int(match[2])


def zone(name: str) -> tzinfo:
    name = (name or "").strip() or DEFAULT_TIME_ZONE
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        if name == DEFAULT_TIME_ZONE:          # Bangladesh has no daylight saving: safe where no zone database exists
            return timezone(timedelta(hours=6), name)
        raise ValidationFailed("That time zone is not known. For Bangladesh use Asia/Dhaka.", f"zone {name!r}") from None


def slot_epoch(day: date, slot: int, post_time: str, zone_name: str) -> float:
    hour, minute = parse_time(post_time)
    first = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone(zone_name))
    return (first + timedelta(hours=slot * SLOT_GAP_HOURS)).timestamp()


def due_slots(now: float, post_time: str, zone_name: str, posts_per_day: int, since: float) -> list[tuple[str, int, float]]:
    """(local day, slot number, post time) of every slot whose picture should exist now. Slots whose time is before
    ``since`` (when autopilot was switched on) are never made, so switching on does not post at once."""
    today = datetime.fromtimestamp(now, zone(zone_name)).date()
    count = max(1, min(int(posts_per_day or 1), MAX_POSTS_PER_DAY))
    out = []
    for day in (today - timedelta(days=1), today, today + timedelta(days=1)):
        for slot in range(count):
            when = slot_epoch(day, slot, post_time, zone_name)
            if when >= since and when - LEAD_SECONDS <= now <= when + GRACE_SECONDS:
                out.append((day.isoformat(), slot, when))
    return out


def item_key(company: str, day: str, slot: int) -> str:
    """One item per Company, day and slot: it is the record's name, so a second one cannot be saved."""
    return "ap-" + hashlib.sha256(f"{company}|{day}|{int(slot)}".encode()).hexdigest()[:32]


def topic_for(topics: list[dict], day: str, slot: int, posts_per_day: int) -> dict:
    """Rotate through the topics in order, the same answer however often it is asked."""
    number = date.fromisoformat(day).toordinal() * max(1, int(posts_per_day)) + int(slot)
    return topics[number % len(topics)]


def auto_approve_blockers(revision: dict, caption: str, brief: str, rules: BrandRules | None) -> list[str]:
    """Why a person must look at this picture. Empty only when the automatic checks found nothing above information."""
    reasons = []
    if revision.get("quality_status") != "passed":
        notes = [n for n in str(revision.get("quality_notes") or "").splitlines() if n]
        reasons.append(notes[0] if notes else "The automatic checks did not pass.")
    if revision.get("human_review_required"):
        lines = [n for n in str(revision.get("review_reasons") or "").splitlines() if n]
        reasons.append(lines[-1] if lines else "A person has to check this picture.")
    banned = banned_claims_in(f"{caption}\n{brief}", rules)
    if banned:
        reasons.append(f"The text uses a claim your brand rules ban: {banned[0]}.")
    return reasons


def clean_settings(data: dict, rules: BrandRules | None, max_caption: int) -> dict:
    """What a manager may save, checked. ``data`` comes from the browser; anything not listed here is ignored."""
    enabled, auto = _flag(data.get("enabled")), _flag(data.get("auto_approve"))
    topics = []
    for row in (data.get("topics") or [])[: MAX_TOPICS + 1]:
        row = row if isinstance(row, dict) else {}
        brief, caption = str(row.get("brief") or "").strip(), str(row.get("caption") or "").strip()
        if not brief and not caption:
            continue
        if not 3 <= len(brief) <= 1500:
            raise ValidationFailed("Each topic needs a picture description of 3 to 1,500 characters.", "topic brief")
        if not caption or len(caption) > max_caption:
            raise ValidationFailed("Each topic needs the text to post with it.", "topic caption")
        banned = banned_claims_in(f"{caption}\n{brief}", rules)
        if banned:
            raise ValidationFailed(f"A topic uses a claim your brand rules ban: {banned[0]}.", "banned claim")
        topics.append({"brief": brief, "caption": caption})
    if len(topics) > MAX_TOPICS:
        raise ValidationFailed("Use at most 30 topics.", "too many topics")
    language = str(data.get("language") or "English")
    shape = str(data.get("aspect_ratio") or "1:1")
    if language not in LANGUAGES or shape not in SHAPES:
        raise ValidationFailed("Choose the language and shape from the list.", f"{language!r} {shape!r}")
    try:
        per_day = int(data.get("posts_per_day") or 1)
    except (TypeError, ValueError):
        per_day = 0
    if not 1 <= per_day <= MAX_POSTS_PER_DAY:
        raise ValidationFailed("Choose 1, 2 or 3 posts a day.", "posts per day")
    post_time = str(data.get("post_time") or DEFAULT_POST_TIME).strip()
    hour, minute = parse_time(post_time)
    if hour + (per_day - 1) * SLOT_GAP_HOURS > 23:
        raise ValidationFailed("Choose an earlier post time: the later posts of the day would fall after midnight.",
                               "slots cross midnight")
    zone_name = str(data.get("time_zone") or DEFAULT_TIME_ZONE).strip()
    zone(zone_name)
    out = {"enabled": int(enabled), "auto_approve": int(enabled and auto), "language": language, "aspect_ratio": shape,
           "posts_per_day": per_day, "post_time": f"{hour:02d}:{minute:02d}", "time_zone": zone_name,
           "facebook_account": str(data.get("facebook_account") or "").strip()[:140],
           "linkedin_account": str(data.get("linkedin_account") or "").strip()[:140], "topics": topics}
    if enabled and not topics:
        raise ValidationFailed("Add at least one topic before switching autopilot on.", "no topics")
    if enabled and not (out["facebook_account"] or out["linkedin_account"]):
        raise ValidationFailed("Choose a connected Facebook Page or LinkedIn account before switching autopilot on.",
                               "no account")
    return out


def _flag(value: Any) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def publication_outcome(rows: list[dict]) -> tuple[str, str]:
    """The item's state from its posts: ('waiting_post_approval' | 'posting' | 'posted' | 'failed' | 'skipped', note)."""
    states = [r.get("status") for r in rows]
    problem = next((str(r.get("error") or "") for r in rows if r.get("error")), "")
    if any(s in ("draft", "pending_approval") for s in states):
        return "waiting_post_approval", "A manager has to approve the post in the Approval Inbox."
    if any(s in ("approved", "scheduled", "publishing") for s in states):
        return "posting", problem
    if "published" in states:
        return "posted", problem if len(set(states)) > 1 else ""
    if "failed" in states:
        return "failed", problem or "The post could not be published."
    return "skipped", "The post was cancelled."
