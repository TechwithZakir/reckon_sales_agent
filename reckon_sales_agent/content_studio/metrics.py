"""Content performance: aggregation, top posts, channel comparison, best times, recommendations and strict CSV import.

The maths is pure (no Frappe). ``FrappeMetricStore`` at the bottom reads and writes the Content Metric DocType on the
caller's thread, always filtered by Company.

Metrics are cumulative snapshots: each row says "at ``captured_at`` this post had N views". A post's numbers are its
latest snapshot. Times follow the rest of the Social Content Agent (contracts.md section 8): stored and passed around as
naive UTC. Anything shown to a person (best times, "posted at") is Asia/Dhaka (UTC+6, no daylight saving). Times a person
types in a CSV are Bangladesh time and are converted to UTC on the way in.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

DHAKA = timezone(timedelta(hours=6), "Asia/Dhaka")
CHANNELS = ("facebook", "instagram", "linkedin", "x", "whatsapp_status", "tiktok", "youtube_shorts",
            "email_newsletter", "blog")
SOURCES = ("api", "csv", "manual")
COUNTS = ("impressions", "reach", "likes", "comments", "shares", "clicks", "saves", "video_views")
MIN_POSTS_FOR_OWN_TIMES = 20           # per channel, then best times come from the company's own data
MIN_POSTS_FOR_ADVICE = 5
MAX_CSV_ROWS = 1000
MAX_CSV_BYTES = 400_000
MAX_COUNT = 2_000_000_000
GENERAL_LABEL = "Based on general patterns, not your data."
OWN_LABEL = "Based on your own posts."
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# Documented default posting times for Bangladesh (Asia/Dhaka). The working week is Sunday to Thursday; Friday is the
# weekly holiday and Saturday is a half-rest day. (weekday 0=Monday .. 6=Sunday, "HH:MM"). These are general habits of
# Bangladeshi audiences (evening scrolling after work, lunch breaks, late-night video), NOT measured for any company,
# and every answer that uses them carries GENERAL_LABEL.
DEFAULT_TIMES: dict[str, tuple[tuple[int, str], ...]] = {
    "facebook": ((6, "20:00"), (1, "20:00"), (3, "21:00"), (4, "10:00")),
    "instagram": ((6, "21:00"), (2, "21:00"), (4, "18:00"), (5, "18:00")),
    "linkedin": ((6, "09:30"), (1, "09:30"), (2, "10:00"), (3, "12:00")),
    "x": ((6, "12:30"), (1, "21:00"), (2, "12:30"), (3, "21:00")),
    "whatsapp_status": ((6, "08:00"), (0, "20:00"), (2, "20:00"), (4, "11:00")),
    "tiktok": ((6, "21:30"), (2, "22:00"), (4, "20:00"), (5, "21:00")),
    "youtube_shorts": ((6, "19:30"), (2, "20:00"), (4, "15:00"), (5, "17:00")),
    "email_newsletter": ((1, "10:00"), (3, "10:00"), (6, "10:00")),
    "blog": ((6, "10:00"), (1, "10:00"), (3, "10:00")),
}


def to_dhaka(value: datetime) -> datetime:
    """Asia/Dhaka time of a datetime; a naive one is UTC."""
    return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).astimezone(DHAKA)


def dhaka_to_utc(value: datetime) -> datetime:
    """Naive UTC for a naive Bangladesh-time datetime (what a person types)."""
    return value.replace(tzinfo=DHAKA).astimezone(timezone.utc).replace(tzinfo=None)


@dataclass(frozen=True)
class MetricRow:
    variant: str
    channel: str
    captured_at: datetime
    posted_at: datetime | None = None
    impressions: int = 0
    reach: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    clicks: int = 0
    saves: int = 0
    video_views: int = 0
    source: str = "api"
    title: str = ""
    hashtags: tuple[str, ...] = ()


@dataclass(frozen=True)
class RowError:
    line: int
    message: str


@dataclass
class ImportResult:
    rows: list[MetricRow] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def metric_key(company: str, variant: str, captured_at: datetime, source: str) -> str:
    """The record name: the same variant, time and source in the same Company always lands on one row."""
    text = f"{company}\x00{variant}\x00{to_dhaka(captured_at).strftime('%Y-%m-%d %H:%M:%S')}\x00{source}"
    return "cm-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:30]


# --------------------------------------------------------------------------- aggregation

def latest_per_variant(rows: list[MetricRow]) -> list[MetricRow]:
    best: dict[str, MetricRow] = {}
    for row in rows:
        current = best.get(row.variant)
        if current is None or row.captured_at >= current.captured_at:
            best[row.variant] = row
    return list(best.values())


def engagement(row: MetricRow) -> int:
    return row.likes + row.comments + row.shares + row.saves + row.clicks


def exposure(row: MetricRow) -> int:
    return row.reach or row.impressions or row.video_views


def rate(row: MetricRow) -> float:
    seen = exposure(row)
    return round(engagement(row) / seen, 4) if seen else 0.0


def filter_rows(rows: list[MetricRow], since: datetime | None = None, until: datetime | None = None,
                channel: str | None = None) -> list[MetricRow]:
    out = []
    for row in rows:
        when = to_dhaka(row.posted_at or row.captured_at)
        if channel and row.channel != channel:
            continue
        if since and when < to_dhaka(since):
            continue
        if until and when > to_dhaka(until):
            continue
        out.append(row)
    return out


def _post_view(row: MetricRow) -> dict:
    return {"variant": row.variant, "channel": row.channel, "title": row.title, "impressions": row.impressions,
            "reach": row.reach, "engagement": engagement(row), "engagement_rate": rate(row),
            "video_views": row.video_views,
            "posted_at": to_dhaka(row.posted_at).isoformat() if row.posted_at else ""}


def top_posts(rows: list[MetricRow], limit: int = 5) -> list[dict]:
    posts = [r for r in latest_per_variant(rows) if exposure(r) > 0]
    posts.sort(key=lambda r: (engagement(r), rate(r)), reverse=True)
    return [_post_view(r) for r in posts[:limit]]


def channel_comparison(rows: list[MetricRow]) -> list[dict]:
    by_channel: dict[str, list[MetricRow]] = defaultdict(list)
    for row in latest_per_variant(rows):
        by_channel[row.channel].append(row)
    out = []
    for channel, posts in by_channel.items():
        seen = sum(exposure(p) for p in posts)
        total = sum(engagement(p) for p in posts if exposure(p))
        out.append({"channel": channel, "posts": len(posts), "impressions": sum(p.impressions for p in posts),
                    "reach": sum(p.reach for p in posts), "engagement": sum(engagement(p) for p in posts), "video_views": sum(p.video_views for p in posts),
                    "engagement_rate": round(total / seen, 4) if seen else 0.0, "rate_known": seen > 0,
                    "reported": reported_fields(posts), "avg_engagement": round(total / len(posts), 1)})
    out.sort(key=lambda r: (r["engagement_rate"], r["engagement"]), reverse=True)
    return out


def summary(rows: list[MetricRow]) -> dict:
    posts = latest_per_variant(rows)
    seen = sum(exposure(p) for p in posts)
    total = sum(engagement(p) for p in posts if exposure(p))
    return {"posts": len(posts), "impressions": sum(p.impressions for p in posts), "reach": sum(p.reach for p in posts),
            "engagement": sum(engagement(p) for p in posts), "video_views": sum(p.video_views for p in posts),
            "engagement_rate": round(total / seen, 4) if seen else 0.0}


def best_hashtags(rows: list[MetricRow], limit: int = 10, min_posts: int = 3) -> list[str]:
    scores: dict[str, list[float]] = defaultdict(list)
    for row in latest_per_variant(rows):
        for tag in set(row.hashtags):
            scores[tag.lower()].append(rate(row))
    ranked = sorted(((sum(v) / len(v), tag) for tag, v in scores.items() if len(v) >= min_posts), reverse=True)
    return [tag for _score, tag in ranked[:limit]]


# --------------------------------------------------------------------------- rollups for the Performance page

STALE_API_HOURS = 48
STALE_IMPORT_DAYS = 14
MIN_POSTS_PER_WEEK = 2


def reported_fields(posts: list[MetricRow]) -> list[str]:
    """Counts that at least one of these posts reports. A count that is 0 everywhere was most likely not given by the channel."""
    return [c for c in COUNTS if any(getattr(p, c) for p in posts)]


def per_post(rows: list[MetricRow], limit: int = 50) -> list[dict]:
    """Every post's latest numbers, newest first, with what its snapshots do not report (a missing number is not a zero)."""
    snapshots: dict[str, int] = defaultdict(int)
    for r in rows:
        snapshots[r.variant] += 1
    posts = sorted(latest_per_variant(rows), key=lambda r: to_dhaka(r.posted_at or r.captured_at), reverse=True)
    out = []
    for r in posts[:limit]:
        view = _post_view(r)
        view.update({"snapshots": snapshots[r.variant], "rate_known": exposure(r) > 0,
                     "captured_at": to_dhaka(r.captured_at).isoformat(),
                     "not_reported": [c for c in ("impressions", "reach") if not getattr(r, c)] if exposure(r) else list(COUNTS[:2])})
        out.append(view)
    return out


def _monday(value: datetime) -> datetime:
    local = to_dhaka(value)
    return (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def week_over_week(rows: list[MetricRow], now: datetime, weeks: int = 6) -> dict:
    """Per Bangladesh week (Monday start) of posting: posts, reach, engagement and rate, plus last full week vs the one before.
    The change is given only when both weeks have at least ``MIN_POSTS_PER_WEEK`` posts; otherwise the page shows ``message``."""
    this_week = _monday(now)
    buckets: dict[datetime, list[MetricRow]] = defaultdict(list)
    for r in latest_per_variant(rows):
        week = _monday(r.posted_at or r.captured_at)
        if week > this_week - timedelta(days=7 * weeks):
            buckets[week].append(r)
    series = []
    for i in range(weeks - 1, -1, -1):
        start = this_week - timedelta(days=7 * i)
        posts = buckets.get(start, [])
        seen = sum(exposure(p) for p in posts)
        total = sum(engagement(p) for p in posts)
        series.append({"week_start": start.date().isoformat(), "in_progress": i == 0, "posts": len(posts),
                       "reach": sum(p.reach for p in posts), "impressions": sum(p.impressions for p in posts),
                       "engagement": total, "engagement_rate": round(total / seen, 4) if seen else 0.0})
    last, before = series[-2], series[-3] if weeks >= 3 else None
    out = {"weeks": series, "change": None, "message": ""}
    if before is None or last["posts"] < MIN_POSTS_PER_WEEK or before["posts"] < MIN_POSTS_PER_WEEK:
        out["message"] = (f"There are not enough posts to compare weeks yet (at least {MIN_POSTS_PER_WEEK} posts in each of "
                          f"the two weeks).")
        return out

    def pct(new: float, old: float) -> float | None:
        return round((new - old) / old * 100, 1) if old else None

    out["change"] = {"from_week": before["week_start"], "to_week": last["week_start"],
                     "engagement_pct": pct(last["engagement"], before["engagement"]),
                     "reach_pct": pct(last["reach"], before["reach"]),
                     "rate_points": round((last["engagement_rate"] - before["engagement_rate"]) * 100, 2)}
    return out


def freshness(rows: list[MetricRow], now: datetime) -> dict:
    """How old the numbers are, with a plain message when they are out of date."""
    if not rows:
        return {"last_updated": "", "age_hours": None, "stale": False, "has_data": False,
                "message": "There are no numbers yet. They appear after a post has been published for a while, or after an import."}
    latest = max(rows, key=lambda r: r.captured_at)
    age = to_dhaka(now) - to_dhaka(latest.captured_at)
    hours = max(0, int(age.total_seconds() // 3600))
    has_api = any(r.source == "api" for r in rows)
    stale = hours > (STALE_API_HOURS if has_api else STALE_IMPORT_DAYS * 24)
    message = ""
    if stale and has_api:
        message = f"These numbers are {hours // 24} days old. The channel connection may need attention; check Channels."
    elif stale:
        message = f"These numbers were last imported {hours // 24} days ago. Import a newer file to refresh them."
    return {"last_updated": to_dhaka(latest.captured_at).isoformat(), "age_hours": hours, "stale": stale, "has_data": True,
            "message": message}


def coverage_notes(rows: list[MetricRow]) -> list[str]:
    """One plain sentence per channel whose numbers are partial, so a missing number is never read as a zero."""
    by_channel: dict[str, list[MetricRow]] = defaultdict(list)
    for r in latest_per_variant(rows):
        by_channel[r.channel].append(r)
    notes = []
    for channel, posts in sorted(by_channel.items()):
        name = channel.replace("_", " ").title()
        if not any(exposure(p) for p in posts):
            notes.append(f"{name} did not report views or reach, so the reaction rate cannot be worked out for it.")
        elif any(not exposure(p) for p in posts):
            notes.append(f"Some {name} posts have no views yet; they are left out of the rate.")
    return notes


# --------------------------------------------------------------------------- best times

def _slot(weekday: int, hhmm: str) -> dict:
    return {"weekday": weekday, "day": WEEKDAYS[weekday], "time": hhmm}


def post_counts(rows: list[MetricRow]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for row in latest_per_variant(rows):
        if row.posted_at:
            counts[row.channel] += 1
    return dict(counts)


def best_times(rows: list[MetricRow], channels: tuple[str, ...] | list[str] | None = None) -> list[dict]:
    """Per channel: up to 3 slots, with ``basis`` ``own`` (>= 20 posts with a post time) or ``general`` plus a label."""
    counts = post_counts(rows)
    out = []
    for channel in channels or CHANNELS:
        posts = [r for r in latest_per_variant(rows) if r.channel == channel and r.posted_at]
        if len(posts) >= MIN_POSTS_FOR_OWN_TIMES:
            buckets: dict[tuple[int, int], list[float]] = defaultdict(list)
            for p in posts:
                local = to_dhaka(p.posted_at)
                buckets[(local.weekday(), local.hour)].append(rate(p))
            ranked = sorted(((sum(v) / len(v), len(v), k) for k, v in buckets.items()), reverse=True)
            slots = [_slot(k[0], f"{k[1]:02d}:00") for _score, _n, k in ranked[:3]]
            out.append({"channel": channel, "basis": "own", "label": OWN_LABEL, "posts": len(posts), "slots": slots})
        else:
            slots = [_slot(d, t) for d, t in DEFAULT_TIMES.get(channel, ())[:3]]
            out.append({"channel": channel, "basis": "general", "label": GENERAL_LABEL, "posts": counts.get(channel, 0),
                        "posts_needed": MIN_POSTS_FOR_OWN_TIMES - counts.get(channel, 0), "slots": slots})
    return out


def slots_text(times: list[dict]) -> str:
    """One line per channel for prompts."""
    return "; ".join(f"{t['channel']}: " + ", ".join(f"{s['day']} {s['time']}" for s in t["slots"]) for t in times)


# --------------------------------------------------------------------------- recommendations

def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def recommendations(rows: list[MetricRow]) -> list[dict]:
    """Plain-language advice from the company's own numbers. Never invents data: little data gives one honest line."""
    posts = latest_per_variant(rows)
    if len(posts) < MIN_POSTS_FOR_ADVICE:
        return [{"kind": "need_data", "basis": "none",
                 "text": f"There are only {len(posts)} posts with numbers so far. Publish a few more, or import your numbers "
                         f"from a spreadsheet, and advice will appear here."}]
    out: list[dict] = []
    channels = [c for c in channel_comparison(rows) if c["posts"] >= 3]
    if len(channels) >= 2:
        top, last = channels[0], channels[-1]
        out.append({"kind": "best_channel", "basis": "own", "channel": top["channel"],
                    "text": f"{top['channel'].replace('_', ' ').title()} works best for you: {_pct(top['engagement_rate'])} of people "
                            f"who saw a post reacted. Give it more of your posts."})
        if top["engagement_rate"] > 0 and last["engagement_rate"] < top["engagement_rate"] / 2:
            out.append({"kind": "weak_channel", "basis": "own", "channel": last["channel"],
                        "text": f"{last['channel'].replace('_', ' ').title()} gets less than half the reactions of "
                                f"{top['channel'].replace('_', ' ').title()}. Try a different style there, or post less often."})
    best = top_posts(rows, 1)
    if best and best[0]["title"]:
        out.append({"kind": "repeat_winner", "basis": "own", "variant": best[0]["variant"],
                    "text": f"Your best post was \"{best[0]['title'][:60]}\". Make another one on the same idea."})
    for t in best_times(rows):
        if t["basis"] == "own" and t["slots"]:
            s = t["slots"][0]
            out.append({"kind": "best_time", "basis": "own", "channel": t["channel"],
                        "text": f"Your {t['channel'].replace('_', ' ')} posts do best on {s['day']} around {s['time']}."})
    tags = best_hashtags(rows, 3)
    if tags:
        out.append({"kind": "hashtags", "basis": "own", "text": "Hashtags that went with your best posts: " + ", ".join("#" + t for t in tags) + "."})
    return out or [{"kind": "steady", "basis": "own", "text": "Your channels are performing evenly. Keep posting steadily and check again next week."}]


# --------------------------------------------------------------------------- strict CSV import

CSV_COLUMNS = ("variant", "captured_at", "posted_at") + COUNTS
_ID = re.compile(r"^[A-Za-z0-9][\w\-. :]{0,139}$")


def _when(text: str) -> datetime | None:
    text = (text or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def parse_csv(text: str, resolve_variants, max_rows: int = MAX_CSV_ROWS) -> ImportResult:
    """Read a metrics CSV. All or nothing: any problem means no row is imported and every problem is listed.

    ``resolve_variants(names) -> {name: {"channel": ..., "title": ..., "posted_at": naive-UTC datetime|None, "hashtags": [...]}}`` for
    the names that belong to the caller's Company; any other name is an error (the same text as a missing one).
    """
    result = ImportResult()
    if len(text.encode("utf-8", "ignore")) > MAX_CSV_BYTES:
        result.errors.append(RowError(0, "The file is too large. Split it into smaller files."))
        return result
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    try:
        header = [h.strip().lower() for h in next(reader)]
    except (StopIteration, csv.Error):
        result.errors.append(RowError(1, "The file is empty."))
        return result
    unknown = [h for h in header if h not in CSV_COLUMNS]
    if unknown or len(set(header)) != len(header):
        result.errors.append(RowError(1, "Use only these column names, once each: " + ", ".join(CSV_COLUMNS) + "."))
        return result
    if "variant" not in header or "captured_at" not in header or not set(header) & set(COUNTS):
        result.errors.append(RowError(1, "The file needs the columns variant, captured_at and at least one number column."))
        return result
    parsed: list[tuple[int, dict]] = []
    try:
        for line, cells in enumerate(reader, start=2):
            if not any(c.strip() for c in cells):
                continue
            if len(parsed) >= max_rows:
                result.errors.append(RowError(line, f"Too many rows. Import at most {max_rows} at a time."))
                return result
            if len(cells) != len(header):
                result.errors.append(RowError(line, "This row has the wrong number of columns."))
                continue
            parsed.append((line, dict(zip(header, (c.strip() for c in cells), strict=True))))
    except csv.Error:
        result.errors.append(RowError(0, "The file could not be read as a spreadsheet export."))
        return result
    known = resolve_variants(sorted({r["variant"] for _l, r in parsed if _ID.match(r["variant"])})) if parsed else {}
    for line, row in parsed:
        if not _ID.match(row["variant"]) or row["variant"] not in known:
            result.errors.append(RowError(line, "This post was not found in your content."))
            continue
        captured = _when(row["captured_at"])
        captured = dhaka_to_utc(captured) if captured else None
        if captured is None:
            result.errors.append(RowError(line, "captured_at must look like 2026-12-14 or 2026-12-14 18:30 (Bangladesh time)."))
            continue
        typed = _when(row.get("posted_at", "")) if row.get("posted_at") else None
        posted = dhaka_to_utc(typed) if typed else (None if row.get("posted_at") else known[row["variant"]].get("posted_at"))
        if row.get("posted_at") and posted is None:
            result.errors.append(RowError(line, "posted_at must look like 2026-12-14 or 2026-12-14 18:30."))
            continue
        numbers, bad = {}, False
        for column in COUNTS:
            raw = row.get(column, "")
            if raw == "":
                numbers[column] = 0
                continue
            if not re.fullmatch(r"\d{1,10}", raw) or int(raw) > MAX_COUNT:
                result.errors.append(RowError(line, f"{column} must be a whole number of 0 or more."))
                bad = True
                break
            numbers[column] = int(raw)
        if bad:
            continue
        info = known[row["variant"]]
        result.rows.append(MetricRow(variant=row["variant"], channel=info.get("channel", ""), captured_at=captured,
                                     posted_at=posted, source="csv", title=str(info.get("title") or "")[:140],
                                     hashtags=tuple(info.get("hashtags") or ()), **numbers))
    if result.errors:
        result.rows = []
    return result


# --------------------------------------------------------------------------- Frappe-backed store (caller's thread only)

class FrappeMetricStore:
    """Reads and writes Content Metric for one Company. Every query filters by Company."""

    DOCTYPE = "Content Metric"

    def __init__(self, company: str):
        import frappe

        self.frappe, self.company = frappe, company

    def read(self, since: datetime | None = None, until: datetime | None = None, channel: str | None = None,
             limit: int = 20000) -> list[MetricRow]:
        filters: dict = {"company": self.company}
        if channel:
            filters["channel"] = channel
        records = self.frappe.get_all(self.DOCTYPE, filters=filters, limit=limit, order_by="captured_at desc",
                                      fields=["variant", "channel", "captured_at", "posted_at", "source", "title",
                                              "hashtags", *COUNTS])
        rows = [MetricRow(variant=r.variant, channel=r.channel, captured_at=_as_dt(r.captured_at),
                          posted_at=_as_dt(r.posted_at) if r.posted_at else None, source=r.source or "api",
                          title=r.title or "", hashtags=tuple(t for t in (r.hashtags or "").split(",") if t),
                          **{c: int(r.get(c) or 0) for c in COUNTS}) for r in records]
        return filter_rows(rows, since, until)

    def upsert(self, rows: list[MetricRow]) -> dict:
        """Insert or update by (variant, captured_at, source). Running it twice gives the same result."""
        created = updated = 0
        for row in rows:
            name = metric_key(self.company, row.variant, row.captured_at, row.source)
            values = {c: getattr(row, c) for c in COUNTS}
            if self.frappe.db.exists(self.DOCTYPE, name):
                doc = self.frappe.get_doc(self.DOCTYPE, name)
                if doc.company != self.company:        # a name collision across Companies is impossible; refuse anyway
                    continue
                doc.update(values)
                doc.save(ignore_permissions=True)
                updated += 1
            else:
                self.frappe.get_doc({"doctype": self.DOCTYPE, "name": name, "company": self.company, "variant": row.variant,
                                     "channel": row.channel, "captured_at": row.captured_at, "posted_at": row.posted_at,
                                     "source": row.source, "title": row.title, "hashtags": ",".join(row.hashtags),
                                     **values}).insert(ignore_permissions=True, set_name=name)
                created += 1
        return {"created": created, "updated": updated}

    def resolve_variants(self, names: list[str]) -> dict[str, dict]:
        """Variants of this Company only. Content Variant belongs to SC1; fields read here: channel, caption, scheduled_for."""
        if not names:
            return {}
        out = {}
        try:
            records = self.frappe.get_all("Content Variant", filters={"name": ["in", names], "company": self.company},
                                          fields=["name", "channel", "caption", "hashtags", "scheduled_for"])
        except Exception:  # noqa: BLE001 - SC1's DocType is missing: nothing can be matched
            return {}
        for r in records:
            out[r.name] = {"channel": r.channel, "title": " ".join((r.caption or "").split())[:80],
                           "posted_at": _as_dt(r.scheduled_for) if r.scheduled_for else None,
                           "hashtags": [t.strip("# ").lower() for t in re.split(r"[,\s]+", r.hashtags or "") if t.strip("# ")]}
        return out


def _as_dt(value) -> datetime:
    """A datetime from the database (naive UTC)."""
    if isinstance(value, datetime):
        return value
    return _when(str(value)[:19]) or datetime(1970, 1, 1)
