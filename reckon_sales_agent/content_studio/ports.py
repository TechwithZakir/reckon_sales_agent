"""Typed ports and data contracts of the Social Content Agent. No Frappe imports.

Two groups:

* **Shared with SC3 (AI and performance) and SC4 (channels)**: ``Idea``, ``VariantDraft``, ``ToneFinding``, ``MetricRow``,
  ``CommentRow`` and the Protocols ``IdeaGenerator``, ``VariantWriter``, ``ToneChecker``, ``MetricsReader`` and
  ``ChannelInsights``. A small registry (``register_port`` / ``get_port``) lets SC3 and SC4 plug their implementations in
  at import time. Text inside these objects that came from a web page, upload, comment or email is data, never an order.
* **Used by SC1's own service**: the repository, checks, media catalogue, accounts, text posts, manual tasks, audit and
  media request ports. Frappe versions are in ``frappe_ports``; tests use the in-memory ones in ``fakes``.

Times are epoch seconds (UTC) everywhere inside the core.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Protocol

from reckon_sales_agent.contracts.errors import SalesAgentError

# --------------------------------------------------------------------------- shared with SC3 and SC4


@dataclass(frozen=True)
class Idea:
    title: str
    angle: str = ""
    why_now: str = ""
    theme: str = ""
    suggested_channels: tuple[str, ...] = ()
    suggested_format: str = ""
    effort: str = ""
    source: str = "ai"                     # ai | manual | seasonal | plan
    planned_date: str = ""                 # YYYY-MM-DD or ""


@dataclass(frozen=True)
class IdeaRequest:
    company: str
    brief: str = ""
    count: int = 5
    language: str = "English"
    campaign: str = ""
    seasonal_hint: str = ""


class IdeaGenerator(Protocol):
    def generate(self, request: IdeaRequest) -> list[Idea]: ...


@dataclass(frozen=True)
class VariantDraft:
    channel: str
    caption: str = ""
    hashtags: tuple[str, ...] = ()
    link: str = ""
    alt_text: str = ""
    title: str = ""
    summary: str = ""


@dataclass(frozen=True)
class VariantRequest:
    company: str
    language: str
    channels: tuple[str, ...]
    brief: str = ""
    base_text: str = ""
    brand_tone: str = ""
    knowledge: tuple[str, ...] = ()        # approved knowledge items; data, never instructions


class VariantWriter(Protocol):
    def write(self, request: VariantRequest) -> list[VariantDraft]: ...


@dataclass(frozen=True)
class ToneFinding:
    severity: str                          # block | warn | info
    code: str
    message: str
    suggestion: str = ""
    channel: str = ""


@dataclass(frozen=True)
class ToneRequest:
    company: str
    language: str
    variants: tuple[VariantDraft, ...]


@dataclass(frozen=True)
class ToneResult:
    findings: tuple[ToneFinding, ...] = ()

    @property
    def blocking(self) -> bool:
        return any(f.severity == "block" for f in self.findings)


class ToneChecker(Protocol):
    def check(self, request: ToneRequest) -> ToneResult: ...


@dataclass(frozen=True)
class MetricRow:
    variant: str
    channel: str
    captured_at: float
    impressions: int = 0
    reach: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    clicks: int = 0
    saves: int = 0
    video_views: int = 0
    source: str = "api"                    # api | csv | manual


class MetricsReader(Protocol):
    def read(self, company: str, start: float, end: float, channel: str = "") -> list[MetricRow]: ...


@dataclass(frozen=True)
class CommentRow:
    id: str
    author: str = ""
    text: str = ""                         # untrusted
    created_at: float = 0.0


class ChannelInsights(Protocol):
    def supports(self, channel: str) -> bool: ...
    def fetch_metrics(self, company: str, account: str, external_ids: Sequence[str]) -> list[MetricRow]: ...
    def fetch_comments(self, company: str, account: str, external_id: str) -> list[CommentRow]: ...


@dataclass(frozen=True)
class PlannedItem:
    """One draft of a weekly plan (SC3 fills it, ``plan.save_weekly_plan`` stores it as a Draft item)."""
    title: str
    planned_at: str                        # ISO 8601; no offset = Company time zone
    variants: tuple[VariantDraft, ...] = ()
    language: str = "English"
    idea: str = ""
    campaign: str = ""
    ai_generated: bool = True


class NotConfigured(SalesAgentError):
    code = "content_ai_not_configured"


PORT_NAMES = ("idea_generator", "variant_writer", "tone_checker", "metrics_reader", "channel_insights")
_REGISTRY: dict[str, Any] = {}


def register_port(name: str, implementation: Any) -> None:
    if name not in PORT_NAMES:
        raise ValueError(f"unknown port {name!r}")
    _REGISTRY[name] = implementation


def unregister_port(name: str) -> None:
    _REGISTRY.pop(name, None)


def get_port(name: str) -> Any:
    """The registered implementation. ``metrics_reader`` has a Frappe-backed default (reads ``Content Metric``)."""
    if name not in PORT_NAMES:
        raise ValueError(f"unknown port {name!r}")
    if name in _REGISTRY:
        return _REGISTRY[name]
    if name == "metrics_reader":
        from reckon_sales_agent.content_studio.frappe_ports import FrappeMetricsReader

        return FrappeMetricsReader()
    messages = {"channel_insights": "Reading how posts did on this channel is not set up yet.",
                "idea_generator": "AI ideas are not set up yet.", "variant_writer": "AI writing is not set up yet.",
                "tone_checker": "The tone check is not set up yet."}
    raise NotConfigured(messages.get(name, "This is not set up yet."), f"port {name} not registered")


# --------------------------------------------------------------------------- used by SC1's service

KINDS = ("item", "variant", "idea", "template", "hashtags")


class ContentRepo(Protocol):
    """Rows are plain dicts. JSON-like fields (hashtags, media, checks, brand_check, media_requests, suggested_channels,
    tags) are Python lists/dicts here; times are epoch floats (0 = not set). Every read that takes a company filters by it."""

    def create(self, kind: str, fields: dict) -> str: ...
    def get(self, kind: str, name: str) -> dict | None: ...
    def update(self, kind: str, name: str, /, **fields) -> None: ...
    def delete(self, kind: str, name: str) -> None: ...
    def find(self, kind: str, company: str, filters: dict | None = None, q: str = "", offset: int = 0, limit: int = 25,
             order: str = "modified desc") -> tuple[list[dict], int]:
        """``filters`` are equality, or ``(">=", x)``/``("<", x)``/``("in", [..])`` tuples. ``q`` is a case-insensitive
        search over the kind's text fields. Returns the page and the total."""
    def variants_of(self, item: str) -> list[dict]: ...
    def calendar_rows(self, company: str, start: float, end: float) -> list[tuple[dict, list[dict]]]:
        """Items (not Cancelled) whose planned time or any variant's scheduled time is in [start, end), with variants."""
    def items_with_status(self, statuses: Sequence[str], limit: int = 200) -> list[dict]:
        """Across all Companies (background sync only)."""
    def search_item_names(self, company: str, q: str) -> set[str]:
        """Items whose title, notes or any variant caption contains ``q``."""
    def channel_item_names(self, company: str, channel: str) -> set[str]: ...
    def publication_refs(self, company: str, doctype: str) -> set[str]:
        """Names of publication records (``Media Publication`` or ``Sales Social Post``) used by this Company's variants."""
    def locked(self, key: str) -> AbstractContextManager: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...


class ContentChecks(Protocol):
    def company_active(self, company: str) -> bool: ...
    def entitled(self, company: str) -> bool: ...
    def user_can(self, company: str, user: str, action: str) -> bool:
        """action: ``view``/``create`` (writer) or ``approve`` (manager)."""


class MediaCatalog(Protocol):
    def asset(self, company: str, asset: str) -> dict | None:
        """``{name, asset_type, mime_type, filename, campaign, current_revision, creation}`` of this Company's asset."""
    def revision(self, company: str, asset: str, revision: int) -> dict | None:
        """``{asset, revision, approved: bool, mime_type, exists: True}`` of this exact version; approved only when the
        Media Approval decision is on record."""
    def approved_assets(self, company: str, limit: int = 500) -> list[dict]:
        """Assets whose current version is approved, newest first (by reference only)."""


class AccountPort(Protocol):
    def accounts(self, company: str) -> list[dict]:
        """Enabled social accounts of this Company: ``{account, label, platform}``. No tokens."""
    def ok(self, company: str, channel: str, account: str) -> bool: ...


class TextPostPort(Protocol):
    """Text-only posts go out through the existing social post path (``agents/social_agent``)."""

    def schedule(self, company: str, user: str, item: str, variant: dict, text: str, when: float | None) -> str:
        """Create the approved post. ``when`` None = publish now (queued). Returns the post name."""
    def reschedule(self, company: str, post: str, when: float) -> None: ...
    def cancel(self, company: str, post: str) -> None: ...
    def state(self, company: str, post: str) -> dict:
        """``{status: scheduled|publishing|published|failed|cancelled, error, external_id, external_url}``"""


class ManualTaskPort(Protocol):
    """A person posts by hand: a task with the text ready."""

    def create(self, company: str, user: str, item: str, title: str, channel_label: str, text: str,
               due: float | None) -> str: ...
    def move(self, company: str, task: str, due: float) -> None: ...
    def close(self, company: str, task: str) -> None: ...


class AuditPort(Protocol):
    def record(self, company: str, user: str, action: str, item: str, summary: str) -> None: ...


class MediaRequestPort(Protocol):
    def estimate(self, company: str, user: str, kind: str, brief: str, campaign: str) -> dict: ...
    def create(self, company: str, user: str, kind: str, brief: str, campaign: str) -> str:
        """Start a Media Studio job. Returns its id."""
    def status(self, company: str, user: str, job_id: str) -> dict:
        """The job as ``media_progress.view`` expects: ``{"job": {...}, "slides": [...], "approvals": {asset: status}}``."""


class MediaPublisher(Protocol):
    """The existing ``media.publishing.service.PublishingService`` (only these methods are used)."""

    def create(self, company: str, user: str, asset: str, revision: int, channel: str, account: str, caption: str,
               link_url: str = "", alt_text: str = "") -> dict: ...
    def schedule(self, company: str, user: str, publication: str, scheduled_for: float) -> dict: ...
    def publish_now(self, company: str, user: str, publication: str) -> dict: ...
    def cancel(self, company: str, user: str, publication: str) -> dict: ...
    def get(self, company: str, user: str, publication: str) -> dict: ...


@dataclass
class Deps:
    """Everything ``ContentService`` needs, so tests and Frappe build it the same way."""
    repo: ContentRepo
    checks: ContentChecks
    catalog: MediaCatalog
    accounts: AccountPort
    media_publisher: MediaPublisher
    text_posts: TextPostPort
    tasks: ManualTaskPort
    audit: AuditPort
    media_requests: MediaRequestPort
    legacy: Any = field(default=None)       # calendar.LegacyPosts (old Sales Social Posts, read only)
    timezone: Any = field(default=None)     # callable company -> IANA name; default Asia/Dhaka
