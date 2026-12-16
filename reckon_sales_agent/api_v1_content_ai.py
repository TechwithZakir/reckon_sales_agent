"""Social Content Agent: AI skills and performance API (docs/content-agent/ai.md).

Every endpoint: authenticate, check the role, resolve the Company on the server (none accepts a Company from the
browser), validate, then call the skill. AI endpoints reserve the Company's AI quota before each model call and show
"AI limit reached" in plain words when it is used up. Everything returned is a draft or a number: nothing here posts,
schedules, approves or replies. Free text from people, pages and comments reaches the model only as quoted data.

GET endpoints are GET here and ``type: "GET"`` in JS. Seams (``_company``, ``_ai``, ``_context`` and so on) are
module-level functions so tests can replace them.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.content_studio import metrics as metrics_mod
from reckon_sales_agent.content_studio.ai.service import need_channels, need_language, week_start
from reckon_sales_agent.content_studio.ai.types import (
    CHANNELS,
    AiLimitReached,
    AiUnavailable,
    BadRequest,
)

USER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})
MANAGER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser",
                           "System Manager"})
RANGES = {"7d": 7, "30d": 30, "90d": 90, "365d": 365, "all": None}
PLAN_CACHE_SECONDS = 7 * 24 * 3600
_NAME = re.compile(r"^(?!.*\.\.)[\w\-. :]{1,140}$")


# --------------------------------------------------------------------------- seams (replaced in tests)

def _company() -> str:
    from reckon_sales_agent.tenant import current_company

    return current_company()


def _user() -> str:
    return frappe.session.user


def _roles() -> set[str]:
    return set(frappe.get_roles())


def _is_manager() -> bool:
    return _user() == "Administrator" or bool(_roles() & MANAGER_ROLES)


def _is_user() -> bool:
    return _is_manager() or bool(_roles() & USER_ROLES)


def _context(company: str, language: str):
    from reckon_sales_agent.content_studio.ai.context import build_context

    ctx = build_context(company, language)
    try:   # the company's own best hashtags help the writer; no data just means none
        return dataclasses.replace(ctx, top_hashtags=tuple(metrics_mod.best_hashtags(_metric_rows(company, None))))
    except Exception:  # noqa: BLE001 - metrics are a nice-to-have for writing
        return ctx


def _ai(company: str):
    from reckon_sales_agent.content_studio.ai.context import build_ai

    return build_ai(company)


def _metric_rows(company: str, since: datetime | None, channel: str | None = None) -> list:
    return metrics_mod.FrappeMetricStore(company).read(since=since, channel=channel)


def _store(company: str):
    return metrics_mod.FrappeMetricStore(company)


def _now() -> datetime:
    """Now, timezone-aware, in Asia/Dhaka (``.date()`` is the Bangladesh date)."""
    return datetime.now(metrics_mod.DHAKA)


def _cache_get(key: str):
    return frappe.cache.get_value(key)


def _cache_set(key: str, value: str) -> None:
    frappe.cache.set_value(key, value, expires_in_sec=PLAN_CACHE_SECONDS)


def _item(company: str, item: str) -> dict:
    """A Content Item of this Company: title, language, notes. Foreign or missing records look the same."""
    row = frappe.db.get_value("Content Item", {"name": item, "company": company}, ["name", "title", "language", "notes"], as_dict=True)
    if not row:
        raise BadRequest("That post cannot be found.")
    return dict(row)


def _item_variants(company: str, item: str) -> list[dict]:
    _item(company, item)
    return [dict(r) for r in frappe.get_all("Content Variant", filters={"item": item, "company": company},
                                            fields=["name", "channel", "caption", "hashtags"], limit=20)]


def _fetch_page(url: str) -> tuple[str, str]:
    from reckon_sales_agent.content_studio.ai.source import fetch_page_text

    return fetch_page_text(url)


# --------------------------------------------------------------------------- helpers

def _require_user() -> None:
    if not _is_user():
        frappe.throw(_("You do not have access to the Social Content Agent."), frappe.PermissionError)


def _require_manager() -> None:
    if not _is_manager():
        frappe.throw(_("Ask a Sales Agent admin or manager to do this."), frappe.PermissionError)


def _run(fn, *args, **kwargs):
    """Call a skill; only plain-language text of expected problems reaches the browser."""
    try:
        return fn(*args, **kwargs)
    except AiLimitReached as exc:
        frappe.throw(_(exc.message_for_user), frappe.ValidationError)
    except AiUnavailable as exc:
        frappe.throw(_(exc.message_for_user), frappe.ValidationError)
    except BadRequest as exc:
        frappe.throw(_(str(exc)), frappe.ValidationError)


def _name(value, what: str) -> str:
    text = str(value or "").strip()
    if not _NAME.match(text):
        frappe.throw(_("Choose {0} from the list.").format(_(what)), frappe.ValidationError)
    return text


def _plain(value):
    """Dataclasses to plain dicts and lists (JSON-safe)."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {k: _plain(v) for k, v in dataclasses.asdict(value).items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def _channels(value):
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            try:
                value = json.loads(text)
            except ValueError:
                value = []
        else:
            value = [c for c in re.split(r"[,\s]+", text) if c]
    return value or []


def _since(range_: str) -> datetime | None:
    if range_ not in RANGES:
        frappe.throw(_("Choose a time range from the list."), frappe.ValidationError)
    days = RANGES[range_]
    return _now() - timedelta(days=days) if days else None


def _channel_filter(channel) -> str | None:
    channel = (channel or "").strip().lower() or None
    if channel and channel not in CHANNELS:
        frappe.throw(_("Choose a channel from the list."), frappe.ValidationError)
    return channel


# --------------------------------------------------------------------------- AI writing (POST)

@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def generate_ideas(brief: str = "", count: int = 5, language: str = "English") -> dict:
    """Post ideas for this Company. Returns {ideas: [{title, angle, why_now, suggested_channels, suggested_format, effort, theme}]}."""
    _require_user()
    company = _company()
    ctx = _context(company, language)
    ideas = _run(_ai(company).generate_ideas, ctx, brief, count, language)
    return {"ideas": _plain(ideas)}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def generate_variants(item: str | None = None, channels=None, topic: str | None = None, language: str | None = None) -> dict:
    """A written draft per channel for a post (``item``) or a topic. Drafts are returned, not saved."""
    _require_user()
    company = _company()
    channels = _channels(channels)
    topic_text = (topic or "").strip()
    if item:
        record = _run(_item, company, _name(item, "a post"))
        topic_text = topic_text or " ".join(f"{record.get('title') or ''}. {record.get('notes') or ''}".split())
        language = language or record.get("language") or "English"
    ctx = _context(company, language or "English")
    variants = _run(_ai(company).write_variants, ctx, topic_text, channels, language)
    return {"variants": _plain(variants)}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=100, seconds=3600)
def suggest_hashtags(channel: str, topic: str, language: str = "English", max_tags: int | None = None) -> dict:
    _require_user()
    company = _company()
    ctx = _context(company, language)
    return _plain(_run(_ai(company).suggest_hashtags, ctx, channel, topic, language, max_tags))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=300, seconds=3600)
def check_tone(item: str | None = None, channel: str | None = None, text: str | None = None, hashtags=None,
               language: str | None = None) -> dict:
    """Tone and facts check of a saved post (every channel version) or of ``text`` on one channel.

    Returns {reports: [{channel, findings: [{severity, code, message, fix, excerpt}], tone_ok, note}], can_submit}.
    Blocking findings stop submission; warnings need an acknowledgement (SC1 enforces both).
    """
    _require_user()
    company = _company()
    ctx = _context(company, language or "English")
    ai = _ai(company)
    jobs: list[tuple[str, str, list]] = []
    if item:
        for v in _run(_item_variants, company, _name(item, "a post")):
            jobs.append((v["channel"], v.get("caption") or "", _channels(v.get("hashtags"))))
        if not jobs:
            frappe.throw(_("This post has no channel versions to check yet."), frappe.ValidationError)
    else:
        jobs.append((channel or "", text or "", _channels(hashtags)))
    reports = [_run(ai.check_tone, ctx, ch, body, tags, language) for ch, body, tags in jobs[:9]]
    return {"reports": _plain(reports), "can_submit": not any(r.blocking for r in reports)}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def repurpose(source_text: str | None = None, url: str | None = None, channels=None, language: str = "English") -> dict:
    """Posts made from pasted text or a public web page (read safely: public addresses only, size and time capped)."""
    _require_user()
    company = _company()
    if bool(source_text and source_text.strip()) == bool(url and url.strip()):
        frappe.throw(_("Give either the text or a web address, not both."), frappe.ValidationError)
    page_title = ""
    if url:
        page_title, source_text = _run(_fetch_page, url)
    ctx = _context(company, language)
    variants = _run(_ai(company).repurpose, ctx, source_text, _channels(channels), language)
    return {"variants": _plain(variants), "source_title": page_title}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=3600)
def weekly_plan(start: str, channels=None, post_count: int = 10, language: str = "English", refresh: int = 0) -> dict:
    """A week of draft posts with a caption per channel. Cached per Company and week, so asking again costs nothing.

    Returns {start, posts: [{title, theme, suggested_format, planned_at, channels, idea, variants: [...]}], note, cached}.
    Hand each post to SC1's create_item; nothing here saves, schedules or sends.
    """
    _require_user()
    company = _company()
    channels = _channels(channels) or ["facebook", "instagram"]
    try:
        count = max(1, min(int(post_count or 10), 14))
    except (TypeError, ValueError):
        count = 10
    monday = _run(week_start, start, _now().date())
    chosen, lang = _run(need_channels, channels), _run(need_language, language)
    key = "rsa_content_plan:" + hashlib.sha256(f"{company}|{monday}|{','.join(chosen)}|{lang}|{count}".encode()).hexdigest()[:32]
    if not int(refresh or 0):
        cached = _cache_get(key)
        if cached:
            data = json.loads(cached) if isinstance(cached, (str, bytes)) else cached
            data["cached"] = True
            return data
    ctx = _context(company, lang)
    try:
        rows = _metric_rows(company, None)
    except Exception:  # noqa: BLE001 - no metrics yet means the general table is used
        rows = []
    times = metrics_mod.slots_text(metrics_mod.best_times(rows, chosen))
    plan = _run(_ai(company).weekly_plan, ctx, monday, chosen, count, lang, times)
    data = _plain(plan)
    _cache_set(key, json.dumps(data, ensure_ascii=False))
    return data


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=100, seconds=3600)
def suggest_replies(comment: str, post_caption: str = "", language: str = "English") -> dict:
    """Two draft replies to a comment. Draft only: nothing is posted. The comment is untrusted text."""
    _require_user()
    company = _company()
    ctx = _context(company, language)
    return {"replies": _plain(_run(_ai(company).suggest_replies, ctx, comment, post_caption, language)),
            "note": "These are drafts. Nothing is posted until a person sends it."}


# --------------------------------------------------------------------------- performance (GET) and import (POST)

@frappe.whitelist(methods=["GET"])
def performance(range: str = "30d", channel: str | None = None) -> dict:  # noqa: A002 - the JS contract names it "range"
    """Rollups for the Performance page: totals, top posts, every post, channel comparison, week over week, how fresh the
    numbers are and plain notes about partial numbers. A number a channel did not report is never shown as a zero."""
    _require_user()
    company = _company()
    chosen = _channel_filter(channel)
    rows = _metric_rows(company, _since(range), chosen)
    all_rows = rows if range == "all" else _metric_rows(company, None, chosen)   # freshness and weeks look further back
    now = _now()
    return {"range": range, "summary": metrics_mod.summary(rows), "top_posts": metrics_mod.top_posts(rows, 5),
            "posts": metrics_mod.per_post(rows, 50), "channels": metrics_mod.channel_comparison(rows),
            "weekly": metrics_mod.week_over_week(all_rows, now), "freshness": metrics_mod.freshness(all_rows, now),
            "notes": metrics_mod.coverage_notes(rows), "has_data": bool(rows)}


@frappe.whitelist(methods=["GET"])
def recommendations(range: str = "90d") -> dict:  # noqa: A002
    """Plain-language advice from the Company's own numbers. Rule based: it costs no AI calls."""
    _require_user()
    rows = _metric_rows(_company(), _since(range))
    return {"recommendations": metrics_mod.recommendations(rows)}


@frappe.whitelist(methods=["GET"])
def best_times(channel: str | None = None) -> dict:
    """Best posting times per channel (Asia/Dhaka). Until a channel has 20 posts of the Company's own, the general table
    is used and every answer says "Based on general patterns, not your data."."""
    _require_user()
    chosen = _channel_filter(channel)
    rows = _metric_rows(_company(), None)
    return {"timezone": "Asia/Dhaka", "channels": metrics_mod.best_times(rows, [chosen] if chosen else None)}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=3600)
def import_metrics(csv_text: str) -> dict:
    """Import metrics from a CSV (columns: variant, captured_at, posted_at, impressions, reach, likes, comments, shares,
    clicks, saves, video_views). All or nothing; running the same file twice changes nothing."""
    _require_manager()
    company = _company()
    store = _store(company)
    result = metrics_mod.parse_csv(str(csv_text or ""), store.resolve_variants)
    if not result.ok:
        shown = [{"line": e.line, "message": e.message} for e in result.errors[:20]]
        return {"imported": False, "created": 0, "updated": 0, "errors": shown,
                "message": _("Nothing was imported. Fix the problems listed and try again.")}
    counts = store.upsert(result.rows)
    return {"imported": True, **counts, "errors": [], "message": _("Numbers saved.")}


def _register_ports() -> None:
    """Plug the AI skills and the metrics reader into SC1's port registry (idempotent; never blocks the module loading)."""
    try:
        from reckon_sales_agent.content_studio.ai.ports_impl import register

        register()
    except Exception:  # noqa: BLE001 - a missing or changed registry must not break the API
        pass


_register_ports()
