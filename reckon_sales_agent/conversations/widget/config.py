"""Widget public configuration, embed snippet and allowed-origin validation (design 8.2, 8.3). Owner: CA3.

The browser sees only ``PublicWidgetConfig``: no Company, no inbox name, no secrets. Pure helpers come first; the two
functions that read the database import Frappe inside.
"""

from __future__ import annotations

import re
from datetime import datetime
from html import escape
from urllib.parse import urlsplit

from reckon_sales_agent.conversations.errors import ChannelError
from reckon_sales_agent.conversations.i18n import Msg
from reckon_sales_agent.conversations.types import PublicWidgetConfig
from reckon_sales_agent.conversations.widget import session as _session
from reckon_sales_agent.providers import captcha

COLOURS = ("grey", "red", "orange", "amber", "green", "teal", "blue", "indigo", "purple", "pink")
POSITIONS = ("Left", "Right")
LOCALES = ("en", "bn")
EMAIL_MODES = ("Off", "Ask", "Required")
OFFHOURS_MODES = ("Show away message", "Collect email", "Hide")
CAPTCHA_MODES = ("Off", "On suspicion", "Always")
PUBLIC_KEY = re.compile(r"^[A-Za-z0-9]{24}$")
CACHE_SECONDS = 60
MAX_ORIGINS = 20
_TEXT_LIMITS = {"title": 60, "tagline": 100, "launcher_label": 30, "welcome_text": 500, "prechat_intro": 300,
                "consent_text": 600, "consent_link": 300}


def validate_origins(text: str) -> list[str]:
    """Normalised, de-duplicated origins from the settings text. Raises ``ChannelError`` (plain) on the first bad line."""
    out: list[str] = []
    for line in re.split(r"[\n,;]+", text or ""):
        line = line.strip()
        if not line:
            continue
        origin = _session.normalise_origin(line, allow_wildcard=True)
        if not origin:
            raise ChannelError(Msg("“{0}” is not a website address we can use. Write it like https://www.example.com (no path). Use https://*.example.com for all subdomains.", line[:60]))
        if origin not in out:
            out.append(origin)
    if len(out) > MAX_ORIGINS:
        raise ChannelError(Msg("Add at most {0} websites.", MAX_ORIGINS))
    return out


def _clean_text(value, limit: int) -> str:
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(value or ""))
    return text.strip()[:limit]


def _link(value: str) -> str:
    text = _clean_text(value, 300)
    if not text:
        return ""
    parts = urlsplit(text)
    if parts.scheme != "https" or not parts.hostname:
        raise ChannelError("The privacy link must start with https://")
    return text


def clean_widget_values(raw: dict) -> dict:
    """Validated values for a Conv Widget Config from what the settings page sent. Unknown keys are ignored."""
    values: dict = {}
    for key, limit in _TEXT_LIMITS.items():
        if key in raw:
            values[key] = _link(raw[key]) if key == "consent_link" else _clean_text(raw[key], limit)
    choices = (("colour", COLOURS), ("position", POSITIONS), ("locale_default", LOCALES),
               ("collect_email_mode", EMAIL_MODES), ("offhours_mode", OFFHOURS_MODES), ("captcha_mode", CAPTCHA_MODES))
    for key, allowed in choices:
        if key in raw:
            if raw[key] not in allowed:
                raise ChannelError(Msg("Choose one of: {0}.", ', '.join(allowed)))
            values[key] = raw[key]
    for key in ("prechat_enabled", "allow_visitor_attachments"):
        if key in raw:
            values[key] = 1 if str(raw[key]).lower() in ("1", "true", "yes", "on") else 0
    for key, low, high in (("max_new_sessions_per_hour", 1, 1000), ("max_messages_per_session_per_hour", 1, 600)):
        if key in raw:
            try:
                values[key] = max(low, min(high, int(raw[key])))
            except (TypeError, ValueError):
                raise ChannelError("Enter a whole number for the hourly limits.") from None
    if "allowed_origins" in raw:
        values["allowed_origins"] = "\n".join(validate_origins(str(raw["allowed_origins"])))
    if "turnstile_site_key" in raw:
        key = _clean_text(raw["turnstile_site_key"], 80)
        if key and not captcha.SITE_KEY.match(key):
            raise ChannelError("The Turnstile site key does not look right. Copy it again from Cloudflare.")
        values["turnstile_site_key"] = key
    # The secret is write-only and never part of the cleaned values: ``clean_secret`` handles it on its own.
    return values


def clean_secret(raw: dict) -> str | None:
    """The new Turnstile secret key from the settings page, or None to leave the saved one as it is."""
    value = raw.get("turnstile_secret")
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if not captcha.SECRET_KEY.match(value):
        raise ChannelError("The Turnstile secret key does not look right. Copy it again from Cloudflare.")
    return value


def build_snippet(site_url: str, public_key: str) -> str:
    """The one-line embed. The key is publishable; the host comes from the site, never from the browser."""
    if not PUBLIC_KEY.match(public_key or ""):
        raise ChannelError("This chat has no key yet. Save the chat settings first.")
    parts = urlsplit((site_url or "").strip())
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ChannelError("The site address is not set.")
    base = f"{parts.scheme}://{parts.netloc}"
    return (f'<script src="{escape(base, quote=True)}/assets/reckon_sales_agent/js/rsa_widget.js" '
            f'data-key="{escape(public_key, quote=True)}" async></script>')


def embed_snippet(company: str, inbox: str, site_url: str) -> str:
    """The snippet for one of the Company's Website inboxes (the Company check is done here, not by the caller)."""
    import frappe

    key = frappe.db.get_value("Conv Widget Config", {"company": company, "inbox": inbox}, "public_key")
    if not key:
        raise ChannelError("This chat has no key yet. Save the chat settings first.")
    return build_snippet(site_url, key)


def new_public_key() -> str:
    import secrets
    import string

    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(24))


def public_view(row: dict, inbox: dict, open_now: bool) -> PublicWidgetConfig:
    """Build the public settings from a config row and its inbox row (pure)."""
    locale = row.get("locale_default") if row.get("locale_default") in LOCALES else "en"
    colour = row.get("colour") if row.get("colour") in COLOURS else "blue"
    mode = row.get("collect_email_mode") if row.get("collect_email_mode") in EMAIL_MODES else "Off"
    return PublicWidgetConfig(
        public_key=row["public_key"], title=row.get("title") or "", welcome_text=row.get("welcome_text") or "",
        tagline=row.get("tagline") or "", colour=colour, position="Left" if row.get("position") == "Left" else "Right",
        launcher_label=row.get("launcher_label") or "", locale=locale,
        prechat_enabled=bool(row.get("prechat_enabled")), collect_email_mode=mode,
        consent_text=row.get("consent_text") or None, consent_link=row.get("consent_link") or None,
        allow_visitor_attachments=bool(row.get("allow_visitor_attachments") and inbox.get("allow_attachments")),
        show_assistant_label=bool(row.get("show_assistant_label", 1)), open_now=open_now)


def widget_public_config(public_key: str) -> PublicWidgetConfig | None:
    """Settings for one key, or None (one answer for unknown, malformed, switched-off and no-origin-listed keys)."""
    found = load_by_key(public_key)
    if not found:
        return None
    row, inbox = found
    return public_view(row, inbox, inbox_open_now(inbox))


def load_by_key(public_key: str) -> tuple[dict, dict] | None:
    """(config row, inbox row) for an enabled Website inbox whose widget has at least one allowed origin; cached 60 s."""
    import frappe

    if not PUBLIC_KEY.match(public_key or ""):
        return None
    cache_key = f"rsa_wcfg:{public_key}"
    cached = frappe.cache.get_value(cache_key)
    if cached is not None:
        return cached or None
    row = frappe.db.get_value("Conv Widget Config", {"public_key": public_key}, "*", as_dict=True)
    result = None
    if row and _session.allowed_list(row.get("allowed_origins")):
        inbox = frappe.db.get_value("Conv Inbox", row.inbox, ["name", "company", "enabled", "channel_type", "title",
                                                              "away_message", "allow_attachments", "business_hours",
                                                              "language_default"], as_dict=True)
        if (inbox and inbox.enabled and inbox.channel_type == "Website" and inbox.company == row.company):
            result = (dict(row), dict(inbox))
    frappe.cache.set_value(cache_key, result or False, expires_in_sec=CACHE_SECONDS)
    return result


def forget_cached(public_key: str) -> None:
    import frappe

    frappe.cache.delete_value(f"rsa_wcfg:{public_key}")


def inbox_open_now(inbox: dict, now: datetime | None = None) -> bool:
    """Inside business hours (or no hours set). If the hours service is not available, treat the inbox as open."""
    if not inbox.get("business_hours"):
        return True
    try:
        from reckon_sales_agent.conversations import hours

        spec = hours_spec(inbox["business_hours"])
        if spec is None:
            return True
        from frappe.utils import now_datetime

        return bool(hours.is_open(spec, now or now_datetime()))
    except NotImplementedError:
        return True
    except Exception:  # noqa: BLE001 - a broken schedule must never close the chat
        return True


def hours_spec(name: str):
    import json

    import frappe

    from reckon_sales_agent.conversations.types import HoursDay, HoursSpec

    doc = frappe.db.get_value("Conv Business Hours", name, ["time_zone", "holidays_json"], as_dict=True)
    if not doc:
        return None
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    days = []
    for day in frappe.get_all("Conv Hours Day", filters={"parent": name}, fields=["weekday", "open_time", "close_time", "closed"]):
        if day.weekday in names:
            days.append(HoursDay(weekday=names.index(day.weekday), open_minute=_minutes(day.open_time),
                                 close_minute=_minutes(day.close_time), closed=bool(day.closed)))
    try:
        holidays = tuple(str(h)[:10] for h in json.loads(doc.holidays_json or "[]"))
    except (ValueError, TypeError):
        holidays = ()
    return HoursSpec(time_zone=doc.time_zone or "UTC", days=tuple(days), holidays=holidays)


def _minutes(value) -> int:
    if value is None:
        return 0
    if hasattr(value, "total_seconds"):
        return int(value.total_seconds() // 60)
    parts = str(value).split(":")
    return int(parts[0]) * 60 + int(parts[1]) if len(parts) >= 2 else 0
