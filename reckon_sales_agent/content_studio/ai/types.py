"""Typed contracts for the content AI skills (dataclasses; no Frappe, no SDK)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from reckon_sales_agent.content_studio.channel_rules import CHANNELS as CHANNEL_NAMES
from reckon_sales_agent.content_studio.channel_rules import RULES

LANGUAGES = ("English", "Bangla")
FORMATS = ("image", "carousel", "video", "text", "story", "article")
EFFORTS = ("low", "medium", "high")
# One table of per-channel rules lives in SC1's ``channel_rules`` (length, hashtags, title, summary). The writer aims for
# the recommended figures; the checks block above the hard ones. CAPTION_LIMITS is (hard characters, recommended hashtags).
CHANNELS = CHANNEL_NAMES
CAPTION_LIMITS = {c: (RULES[c].max_chars, RULES[c].recommended_hashtags) for c in CHANNELS}


class AiLimitReached(Exception):
    """The Company's monthly AI calls are used up. The message is plain words for the browser."""

    message_for_user = "AI limit reached. You can still write posts by hand. The limit resets next month."


class AiUnavailable(Exception):
    """AI is not set up for this Company, or the service failed twice. ``message_for_user`` is plain words."""

    def __init__(self, message_for_user: str):
        super().__init__(message_for_user)
        self.message_for_user = message_for_user


class BadRequest(ValueError):
    """The request is not valid; the message is plain words for the browser."""


@dataclass(frozen=True)
class Fact:
    """An approved, unexpired Sales Knowledge Item. Competitor items are never passed in."""
    title: str
    text: str


@dataclass(frozen=True)
class Context:
    """What every skill knows about the Company. Built on the server; the browser never supplies it."""
    company: str
    language: str = "English"
    brand_summary: str = ""
    business_summary: str = ""
    banned_claims: tuple[str, ...] = ()
    banned_phrases: tuple[str, ...] = ()
    competitor_names: tuple[str, ...] = ()
    facts: tuple[Fact, ...] = ()
    campaigns: tuple[str, ...] = ()
    hashtag_sets: tuple[str, ...] = ()
    top_hashtags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Idea:
    title: str
    angle: str
    why_now: str
    suggested_channels: tuple[str, ...]
    suggested_format: str
    effort: str
    theme: str = ""


@dataclass(frozen=True)
class Finding:
    severity: Literal["blocking", "warning"]
    code: str
    message: str          # what is wrong, plain words
    fix: str              # what to do about it, plain words
    excerpt: str = ""


@dataclass(frozen=True)
class VariantDraft:
    channel: str
    language: str
    caption: str
    hashtags: tuple[str, ...] = ()
    title: str = ""        # email_newsletter and blog
    summary: str = ""      # email_newsletter and blog
    findings: tuple[Finding, ...] = ()

    @property
    def blocked(self) -> bool:
        return any(f.severity == "blocking" for f in self.findings)


@dataclass(frozen=True)
class ToneReport:
    channel: str
    findings: tuple[Finding, ...]
    tone_ok: bool = True
    note: str = ""         # plain words when the AI part was skipped

    @property
    def blocking(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity == "blocking")

    @property
    def warnings(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity == "warning")


@dataclass(frozen=True)
class HashtagSuggestion:
    channel: str
    language: str
    tags: tuple[str, ...]


@dataclass(frozen=True)
class ReplySuggestion:
    text: str
    tone: str


@dataclass(frozen=True)
class PlannedPost:
    """One draft of the weekly plan, shaped for SC1's ``create_item`` (title, language, planned_at, idea, variants)."""
    title: str
    theme: str
    suggested_format: str
    planned_at: str                  # ISO local time in Asia/Dhaka, e.g. 2026-12-21T19:00:00
    channels: tuple[str, ...]
    variants: tuple[VariantDraft, ...] = field(default_factory=tuple)
    idea: str = ""


@dataclass(frozen=True)
class WeeklyPlan:
    start: str                       # Monday of the week, ISO date
    posts: tuple[PlannedPost, ...]
    note: str = ""
    cached: bool = False
