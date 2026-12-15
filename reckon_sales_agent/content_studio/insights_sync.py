"""Scheduled pull of channel insights into Content Metric (source ``api``).

The decision logic is pure (``is_due``, ``plan``, ``to_store_rows``) so it is tested without a database.
``run`` takes a repository and a ``ChannelInsights`` port; ``run_all`` wires the Frappe versions.

Rules:
* Only Published variants that have a platform post id and a connected account are read.
* A newer post is read often, an older one rarely, one older than ``STOP_AFTER_DAYS`` never.
* One failing account never stops the others; a failure is kept as a plain sentence, never a token or URL.
* Rows are keyed by (variant, captured_at, source) and ``captured_at`` is cut to the hour, so a rerun in the same
  hour writes the same rows again instead of new ones.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from reckon_sales_agent.content_studio import metrics as m
from reckon_sales_agent.content_studio.ports import ChannelInsights
from reckon_sales_agent.content_studio.ports import MetricRow as PortRow

BATCH = 20                      # posts asked of one account in one call
STOP_AFTER_DAYS = 30
MAX_ACCOUNTS_PER_RUN = 200
PLAIN_FAILURE = "We could not read how posts did on this account just now. We will try again later."
_SECRET = re.compile(r"https?://|token|secret|key|bearer", re.I)


@dataclass(frozen=True)
class DueVariant:
    company: str
    variant: str                # Content Variant name
    channel: str                # slug, for example "facebook"
    account: str                # Sales Social Account name
    external_id: str            # the platform's post id
    published_at: datetime      # naive UTC
    last_read: datetime | None = None   # newest api metric, naive UTC
    title: str = ""
    hashtags: tuple[str, ...] = ()


@dataclass
class SyncReport:
    read: int = 0
    stored: int = 0
    skipped: dict[str, int] = field(default_factory=dict)
    failures: list[dict] = field(default_factory=list)   # {company, account, message}

    def skip(self, reason: str, n: int = 1) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + n


class InsightsRepo(Protocol):
    def published_variants(self) -> list[DueVariant]: ...
    def store(self, company: str, rows: list[m.MetricRow]) -> dict: ...


def interval_for(age: timedelta) -> timedelta | None:
    """How long to wait between reads for a post of this age; None = stop reading it."""
    if age > timedelta(days=STOP_AFTER_DAYS):
        return None
    if age <= timedelta(days=2):
        return timedelta(hours=3)
    if age <= timedelta(days=14):
        return timedelta(hours=24)
    return timedelta(days=7)


def is_due(v: DueVariant, now: datetime) -> bool:
    gap = interval_for(now - v.published_at)
    if gap is None:
        return False
    return v.last_read is None or now - v.last_read >= gap


def plan(variants: list[DueVariant], now: datetime, supports) -> tuple[dict[tuple[str, str], list[DueVariant]], dict[str, int]]:
    """Group due variants by (company, account). ``supports(channel)`` is the port's check."""
    groups: dict[tuple[str, str], list[DueVariant]] = {}
    skipped: dict[str, int] = {}
    for v in variants:
        if not (v.external_id and v.account and v.company):
            skipped["no_post_id_or_account"] = skipped.get("no_post_id_or_account", 0) + 1
        elif not supports(v.channel):
            skipped["channel_has_no_insights"] = skipped.get("channel_has_no_insights", 0) + 1
        elif not is_due(v, now):
            skipped["not_due"] = skipped.get("not_due", 0) + 1
        else:
            groups.setdefault((v.company, v.account), []).append(v)
    return groups, skipped


def _hour(now: datetime) -> datetime:
    return now.replace(minute=0, second=0, microsecond=0)


def to_store_rows(rows: list[PortRow], by_post: dict[str, DueVariant], now: datetime) -> list[m.MetricRow]:
    """Port rows (keyed by platform post id) to Content Metric rows keyed by the Content Variant. Unknown ids are dropped."""
    out = []
    for r in rows:
        v = by_post.get(r.variant)
        if not v:
            continue
        out.append(m.MetricRow(variant=v.variant, channel=v.channel, captured_at=_hour(now), posted_at=v.published_at,
                               impressions=max(0, int(r.impressions or 0)), reach=max(0, int(r.reach or 0)),
                               likes=max(0, int(r.likes or 0)), comments=max(0, int(r.comments or 0)),
                               shares=max(0, int(r.shares or 0)), clicks=max(0, int(r.clicks or 0)),
                               saves=max(0, int(r.saves or 0)), video_views=max(0, int(r.video_views or 0)),
                               source="api", title=v.title, hashtags=v.hashtags))
    return out


def plain(exc: BaseException) -> str:
    """A message safe to keep: the adapter's own plain sentence, unless it looks like it carries a URL or secret."""
    text = " ".join(str(exc).split())[:200]
    return PLAIN_FAILURE if (not text or _SECRET.search(text)) else text


def run(repo: InsightsRepo, insights: ChannelInsights, now: datetime | None = None) -> SyncReport:
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    report = SyncReport()
    groups, skipped = plan(repo.published_variants(), now, insights.supports)
    for reason, n in skipped.items():
        report.skip(reason, n)
    for (company, account), due in list(groups.items())[:MAX_ACCOUNTS_PER_RUN]:
        for i in range(0, len(due), BATCH):
            batch = due[i:i + BATCH]
            by_post = {v.external_id: v for v in batch}
            try:
                found = insights.fetch_metrics(company, account, list(by_post))
                rows = to_store_rows(found, by_post, now)
                report.read += len(found)
                if rows:
                    done = repo.store(company, rows)
                    report.stored += int(done.get("created", 0)) + int(done.get("updated", 0))
            except Exception as exc:  # noqa: BLE001 - one account must not stop the others
                report.failures.append({"company": company, "account": account, "message": plain(exc)})
                break           # the rest of this account will fail the same way
    return report


# --------------------------------------------------------------------------- Frappe wiring (scheduler thread)

class FrappeInsightsRepo:
    def __init__(self) -> None:
        import frappe

        self.frappe = frappe

    def published_variants(self) -> list[DueVariant]:
        f = self.frappe
        since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=STOP_AFTER_DAYS)
        records = f.get_all("Content Variant", filters={"status": "Published", "external_id": ["!=", ""],
                                                        "modified": [">", since - timedelta(days=1)]},
                            fields=["name", "company", "channel", "account", "external_id", "scheduled_for", "modified",
                                    "title", "hashtags"], limit=5000)
        names = [r.name for r in records]
        last: dict[str, datetime] = {}
        if names:
            for row in f.get_all("Content Metric", filters={"variant": ["in", names], "source": "api"},
                                 fields=["variant", "captured_at"], order_by="captured_at asc", limit=20000):
                last[row.variant] = m._as_dt(row.captured_at)      # ascending, so the newest wins
        slugs = _slugs()
        out = []
        for r in records:
            at = m._as_dt(r.scheduled_for or r.modified)
            tags = tuple(t.strip('# []"\'').lower() for t in re.split(r"[,\s]+", str(r.hashtags or "")) if t.strip('# []"\''))
            out.append(DueVariant(company=r.company or "", variant=r.name, channel=slugs.get(r.channel, r.channel or ""),
                                  account=r.account or "", external_id=r.external_id or "", published_at=at,
                                  last_read=last.get(r.name), title=(r.title or "")[:80], hashtags=tags))
        return out

    def store(self, company: str, rows: list[m.MetricRow]) -> dict:
        return m.FrappeMetricStore(company).upsert(rows)


def _slugs() -> dict[str, str]:
    from reckon_sales_agent.providers.social.ports_bridge import CHANNEL_SLUGS

    return {label: slug for slug, label in CHANNEL_SLUGS.items()}


def run_all() -> dict[str, Any]:
    """Scheduler job (hourly): read insights for Published variants of every Company, each through its own account."""
    import frappe

    from reckon_sales_agent.agents.social_agent import register_ports
    from reckon_sales_agent.content_studio.ports import get_port

    register_ports()
    report = run(FrappeInsightsRepo(), get_port("channel_insights"))
    frappe.db.commit()
    if report.failures:
        frappe.logger("content_insights").warning("insights read failed for %s account(s)", len(report.failures))
    return {"read": report.read, "stored": report.stored, "skipped": report.skipped, "failed": len(report.failures)}
