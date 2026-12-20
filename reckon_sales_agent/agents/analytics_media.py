"""Analytics inputs from media work: generation usage, provider cost and approval waiting time (design 2.6, 4.6).

A small typed reader. It only READS the Media Studio records (Media Generation Usage, Media Asset Revision, Media
Generation Job) and never edits ``media/``. Nothing is invented: a month with no rows gives zeros and the
recommendations say there is not enough data (design 4.6: "must not fabricate missing metrics").

``summarise_usage`` and ``summarise_waits`` are pure over plain row dicts so they are unit-tested; ``read_media_analytics``
loads the rows for one Company. Money is in the usage rows' own currency (USD today); a mixed-currency month is reported
per currency, never summed across them.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

RECONCILED, RESERVED, RELEASED = "Reconciled", "Reserved", "Released"
FAILED_JOB_STATES = ("failed",)


@dataclass(frozen=True)
class ProviderCost:
    provider: str
    model: str
    jobs: int
    estimated: float
    actual: float


@dataclass(frozen=True)
class MediaUsage:
    """Spend of the media work in the window. ``counted`` = actual for reconciled rows + estimate for reserved ones."""
    currency: str
    jobs: int
    reserved: int
    reconciled: int
    released: int
    estimated: float
    actual: float
    counted: float
    by_provider: tuple[ProviderCost, ...] = ()


@dataclass(frozen=True)
class ApprovalWaits:
    """How long creatives wait for a person: finished approvals and the ones still waiting."""
    decided: int
    avg_hours: float
    max_hours: float
    pending: int
    oldest_pending_hours: float


@dataclass(frozen=True)
class JobOutcomes:
    total: int
    failed: int
    by_status: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class MediaAnalytics:
    days: int
    usage: tuple[MediaUsage, ...]
    waits: ApprovalWaits
    jobs: JobOutcomes
    approved_assets: int
    monthly_limit: float | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def _hours(start: Any, end: Any) -> float | None:
    if not start or not end:
        return None
    try:
        delta = (end - start).total_seconds() if isinstance(end, datetime) and isinstance(start, datetime) else None
    except TypeError:
        delta = None
    return max(delta, 0.0) / 3600 if delta is not None else None


def summarise_usage(rows: list[dict]) -> tuple[MediaUsage, ...]:
    """Group Media Generation Usage rows by currency, with the cost per provider and model."""
    by_currency: dict[str, list[dict]] = {}
    for row in rows:
        by_currency.setdefault(row.get("currency") or "USD", []).append(row)
    out = []
    for currency, group in sorted(by_currency.items()):
        providers: dict[tuple[str, str], list[float | int]] = {}
        estimated = actual = counted = 0.0
        for row in group:
            status = row.get("status")
            est, act = float(row.get("estimated_cost") or 0), float(row.get("actual_cost") or 0)
            if status == RECONCILED:
                counted += act
                actual += act
                estimated += est
            elif status == RESERVED:
                counted += est
                estimated += est
            key = (row.get("provider") or "(unknown)", row.get("model") or "")
            slot = providers.setdefault(key, [0, 0.0, 0.0])
            if status != RELEASED:
                slot[0] += 1
                slot[1] += est
                slot[2] += act if status == RECONCILED else 0.0
        out.append(MediaUsage(
            currency=currency, jobs=len({r.get("job") for r in group if r.get("status") != RELEASED}),
            reserved=sum(r.get("status") == RESERVED for r in group),
            reconciled=sum(r.get("status") == RECONCILED for r in group),
            released=sum(r.get("status") == RELEASED for r in group),
            estimated=round(estimated, 6), actual=round(actual, 6), counted=round(counted, 6),
            by_provider=tuple(ProviderCost(p, m, int(v[0]), round(v[1], 6), round(v[2], 6))
                              for (p, m), v in sorted(providers.items(), key=lambda kv: -kv[1][2]))))
    return tuple(out)


def only_reviewable(revisions: list[dict], reviewable) -> list[dict]:
    """Drop waiting versions the Approval Inbox would not offer, so Analytics and the inbox count the same things.

    ``reviewable(asset, revision) -> bool`` is the inbox's own test (saved to Drive, or its draft file still exists).
    A version that fails it (an expired draft) can be neither previewed nor approved, so it is not "waiting for you".
    When the test itself fails the version is kept: when in doubt, show it, like the inbox does.
    """
    out = []
    for row in revisions:
        if row.get("approval_status") == "pending_approval":
            try:
                if not reviewable(row.get("asset"), row.get("revision")):
                    continue
            except Exception:  # noqa: BLE001
                pass
        out.append(row)
    return out


def summarise_waits(revisions: list[dict], now: datetime) -> ApprovalWaits:
    """``revisions``: Media Asset Revision rows (``creation``, ``approval_status``, ``approved_on``). Rejected ones carry
    their decision time in ``decided_on`` when the caller joined the Media Approval row."""
    waits, pending = [], []
    for row in revisions:
        status = row.get("approval_status")
        if status == "pending_approval":
            hours = _hours(row.get("creation"), now)
            if hours is not None:
                pending.append(hours)
        elif status in ("approved", "rejected"):
            hours = _hours(row.get("creation"), row.get("approved_on") or row.get("decided_on"))
            if hours is not None:
                waits.append(hours)
    return ApprovalWaits(decided=len(waits), avg_hours=round(sum(waits) / len(waits), 2) if waits else 0.0,
                         max_hours=round(max(waits), 2) if waits else 0.0, pending=len(pending),
                         oldest_pending_hours=round(max(pending), 2) if pending else 0.0)


def summarise_jobs(jobs: list[dict]) -> JobOutcomes:
    counts: dict[str, int] = {}
    for job in jobs:
        counts[job.get("status") or "unknown"] = counts.get(job.get("status") or "unknown", 0) + 1
    return JobOutcomes(total=len(jobs), failed=sum(counts.get(s, 0) for s in FAILED_JOB_STATES), by_status=counts)


def read_media_analytics(company: str, days: int = 30) -> MediaAnalytics:
    """Load and summarise the Company's media records for the last ``days`` days (Frappe; one Company only)."""
    import frappe
    from frappe.utils import add_days, now_datetime, nowdate

    since = f"{add_days(nowdate(), -(days - 1))} 00:00:00"
    usage = frappe.get_all("Media Generation Usage", filters={"company": company, "creation": [">=", since]},
                           fields=["job", "status", "provider", "model", "estimated_cost", "actual_cost", "currency"],
                           limit=20000)
    revisions = frappe.get_all("Media Asset Revision", filters={"company": company, "creation": [">=", since]},
                               fields=["asset", "revision", "approval_status", "approved_on", "creation"], limit=20000)
    rejected = {(r.asset, r.revision): r.decided_on for r in frappe.get_all(
        "Media Approval", filters={"company": company, "decision": "rejected", "creation": [">=", since]},
        fields=["asset", "revision", "decided_on"], limit=20000)}
    for row in revisions:
        row["decided_on"] = rejected.get((row["asset"], row["revision"]))
    if any(r.get("approval_status") == "pending_approval" for r in revisions):
        from reckon_sales_agent.api_v1_media import default_media_service

        service = default_media_service()
        check = getattr(service, "draft_available", None)
        if check:
            revisions = only_reviewable(revisions, lambda asset, revision: check(company, asset, revision))
    jobs = frappe.get_all("Media Generation Job", filters={"company": company, "creation": [">=", since],
                                                           "parent_job": ["is", "not set"]},
                          fields=["status"], limit=20000)
    brand_limit = frappe.db.get_value("Brand Profile", company, "monthly_media_budget") if frappe.db.exists(
        "Brand Profile", company) else None
    limit = float(brand_limit or 0) or float(frappe.conf.get("rsa_media_monthly_budget") or 5.0)
    return MediaAnalytics(days=days, usage=summarise_usage(usage), waits=summarise_waits(revisions, now_datetime()),
                          jobs=summarise_jobs(jobs), approved_assets=sum(r.approval_status == "approved" for r in revisions),
                          monthly_limit=limit)


# --------------------------------------------------------------------------- recommendations


def _plain(template: str, *args: Any) -> str:
    return template.format(*args)


def media_recommendations(media: MediaAnalytics | None, tr=_plain) -> list[str]:
    """Plain advice from media facts only. Silent when there is nothing recorded.

    ``tr(template, *args)`` puts the sentence in the user's language; the default is plain English, so this stays pure.
    The templates use {0}, {1}, {2} so one translation fits every number."""
    if media is None:
        return []
    tips: list[str] = []
    waits = media.waits
    if waits.pending and waits.oldest_pending_hours >= 48:
        tips.append(tr("{0} creatives are waiting for approval; the oldest has waited {1} hours. "
                       "Approve or reject them so campaigns are not held up.", waits.pending, int(waits.oldest_pending_hours))
                    if waits.pending != 1 else
                    tr("1 creative is waiting for approval; it has waited {0} hours. "
                       "Approve or reject it so campaigns are not held up.", int(waits.oldest_pending_hours)))
    elif waits.decided >= 3 and waits.avg_hours >= 24:
        tips.append(tr("Creatives wait about {0} hours for approval on average. "
                       "Ask another approver to share the reviewing.", int(waits.avg_hours)))
    if media.jobs.total >= 5 and media.jobs.failed * 100 >= 20 * media.jobs.total:
        tips.append(tr("{0} of {1} creative jobs failed. Check the Drive connection "
                       "and the provider setting before making more.", media.jobs.failed, media.jobs.total))
    for usage in media.usage:
        if media.monthly_limit and usage.currency == "USD" and usage.counted >= 0.8 * media.monthly_limit:
            tips.append(tr("Picture and video spend is {0} of the {1} monthly "
                           "limit. Use the economy tier for drafts, or raise the limit.",
                           f"{usage.counted:.2f}", f"{media.monthly_limit:.2f}"))
        if usage.reconciled >= 3 and media.approved_assets:
            per = usage.actual / media.approved_assets
            tips.append(tr("Each approved creative cost about {0} {1} (including the ones not used).",
                           f"{per:.2f}", usage.currency))
    return tips


def ai_recommendations(metrics: dict | None = None, segments: list[dict] | None = None,
                       sources: list[dict] | None = None, media: MediaAnalytics | None = None,
                       runs: dict | None = None, tr=_plain) -> list[str]:
    """Campaign recommendations: the existing rule-based insight code, plus what media usage and runs show.

    ``runs`` is ``runtime.observability.metrics_snapshot()``; used only for facts it records (failures, approvals)."""
    from reckon_sales_agent.agents.analytics import recommendations

    tips = recommendations(metrics, segments, sources)
    extra = media_recommendations(media, tr)
    if runs and runs.get("total", 0) >= 5 and runs.get("failure_rate", 0) >= 0.3:
        extra.append(tr("Many agent runs ended in failure this week. Open the runs list and read the first failed step."))
    waiting = (runs or {}).get("approval_wait_seconds", {})
    if waiting.get("oldest_waiting", 0) >= 48 * 3600:
        extra.append(tr("An agent run has waited more than two days for an approval. Decide it or cancel it."))
    not_enough = "Not enough data for a confident recommendation yet; keep the pilot running."
    return [t for t in tips if not (extra and t == not_enough)] + extra
