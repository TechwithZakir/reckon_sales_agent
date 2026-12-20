"""Alerts for failures that could affect customer data, cost or publishing (design 16, closing paragraph).

``check()`` is scheduled by the lead (suggested: every 15 minutes, ``scheduler_events["cron"]["*/15 * * * *"]``).
``evaluate()`` is pure: a snapshot and thresholds in, a list of ``Alert`` out, so every rule is unit-tested without a
bench. Writing is separate (``deliver``): an Error Log entry (searchable, kept by Frappe's log clearing) and a
notification to System Managers. The same alert is not written again for ``DEDUP_SECONDS``.

Alert texts are plain language and carry counts, never customer content, tokens, prompts or file names.
Thresholds can be overridden in site config: ``rsa_alert_thresholds`` = {"queue_age_seconds": 600, ...}.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, fields

from reckon_sales_agent.observability.metrics import OpsSnapshot, collect

DEDUP_SECONDS = 6 * 3600
CRITICAL, WARNING = "critical", "warning"


@dataclass(frozen=True)
class Thresholds:
    queue_age_seconds: int = 900               # oldest waiting background job
    queue_depth: int = 200
    failed_jobs: int = 0                       # RQ failed registry: any failed job needs a look (19 once read as fine)
    database_errors_per_hour: int = 5
    worker_failures_per_hour: int = 10
    stale_running_runs: int = 1                # agent runs with no heartbeat for 5 minutes (stuck)
    run_failure_rate: float = 0.30             # failed / finished agent runs
    media_cost_per_day: float = 25.0           # platform-wide, USD; a spike or a runaway loop
    media_fallback_rate: float = 0.50
    provider_error_count: int = 25             # 429 + 5xx + timeouts in the window
    upload_failure_rate: float = 0.20          # Drive upload failures / jobs, last day
    upload_failures_min: int = 3               # ... but only when at least this many failed
    revoked_connections: int = 1               # any Company whose Drive needs reconnecting
    publish_overdue: int = 1                   # scheduled posts more than 10 minutes late
    publish_failures_24h: int = 3
    orphaned_temp_files: int = 25
    cleanup_failures: int = 1
    release_smoke_bad: bool = True             # last smoke test not "passed"
    cost_per_company_per_day: float = 10.0     # one Company's media spend: handled in the Company snapshot
    lead_dead_letters: int = 10                # failed planned searches waiting for a retry, per Company


@dataclass(frozen=True)
class Alert:
    code: str
    severity: str
    message: str                               # plain language, what happened
    action: str                                # what to do first
    scope: str = "platform"                    # "platform" or a Company name
    value: float = 0.0
    threshold: float = 0.0

    @property
    def key(self) -> str:
        return f"{self.code}|{self.scope}"


def thresholds_from(config: dict | None) -> Thresholds:
    allowed = {f.name: f for f in fields(Thresholds)}
    clean = {}
    for key, value in (config or {}).items():
        if key in allowed and isinstance(value, (int, float)) and not isinstance(value, bool):
            clean[key] = type(getattr(Thresholds(), key))(value)
    return Thresholds(**clean)


def evaluate(snapshot: OpsSnapshot, t: Thresholds | None = None, cost_today: float | None = None) -> list[Alert]:
    t = t or Thresholds()
    scope = snapshot.company or "platform"
    out: list[Alert] = []

    def add(code, severity, message, action, value=0.0, threshold=0.0):
        out.append(Alert(code, severity, message, action, scope, float(value), float(threshold)))

    queue = snapshot.get("queue")
    if queue:
        if queue.get("oldest_age_seconds", 0) > t.queue_age_seconds:
            add("queue_age", CRITICAL, f"Background work has been waiting for {queue['oldest_age_seconds'] // 60} minutes.",
                "Check that the workers are running (supervisor), then the queue runbook.", queue["oldest_age_seconds"], t.queue_age_seconds)
        if queue.get("depth", 0) > t.queue_depth:
            add("queue_depth", WARNING, f"{queue['depth']} background jobs are waiting.", "Check for a stuck worker or a flood of requests.",
                queue["depth"], t.queue_depth)
        if queue.get("failed_jobs", 0) > t.failed_jobs:
            add("worker_failed_jobs", WARNING, f"{queue['failed_jobs']} background jobs have failed.", "Open the failed jobs and the Error Log.",
                queue["failed_jobs"], t.failed_jobs)
    database = snapshot.get("database")
    if database:
        if database.get("database_errors_last_hour", 0) >= t.database_errors_per_hour:
            add("database_errors", CRITICAL, f"{database['database_errors_last_hour']} database errors in the last hour.",
                "Check MariaDB health and connections before anything else.", database["database_errors_last_hour"], t.database_errors_per_hour)
        if database.get("worker_failures_last_hour", 0) >= t.worker_failures_per_hour:
            add("worker_failures", WARNING, f"{database['worker_failures_last_hour']} background job errors in the last hour.",
                "Read the newest Error Log entries.", database["worker_failures_last_hour"], t.worker_failures_per_hour)
    runtime = snapshot.get("runtime")
    if runtime:
        if runtime.get("stale_running", 0) >= t.stale_running_runs:
            add("stuck_runs", CRITICAL, f"{runtime['stale_running']} agent runs look stuck (no sign of life for 5 minutes).",
                "The recovery sweep restarts them; if it does not, see the stuck-queue runbook.", runtime["stale_running"], t.stale_running_runs)
        if runtime.get("failure_rate", 0.0) > t.run_failure_rate and runtime.get("total", 0) >= 5:
            add("run_failure_rate", WARNING, f"{round(runtime['failure_rate'] * 100)}% of recent agent runs failed.",
                "Look at the latest failed runs for a shared cause (provider, budget, permission).", runtime["failure_rate"], t.run_failure_rate)
    media = snapshot.get("media")
    if media:
        errors = sum((media.get("provider_errors") or {}).values())
        if errors > t.provider_error_count:
            add("provider_errors", WARNING, f"The image service returned {errors} errors.", "Check the provider status page; fallback may be needed.",
                errors, t.provider_error_count)
        if media.get("fallback_rate", 0.0) > t.media_fallback_rate and media.get("provider_calls", 0) >= 10:
            add("fallback_rate", WARNING, f"{round(media['fallback_rate'] * 100)}% of picture requests needed the backup provider.",
                "The main provider may be down.", media["fallback_rate"], t.media_fallback_rate)
        if media.get("orphaned_temp_files", 0) > t.orphaned_temp_files:
            add("orphaned_temp_files", WARNING, f"{media['orphaned_temp_files']} temporary folders belong to no job.",
                "Run the cleanup sweep; check disk space.", media["orphaned_temp_files"], t.orphaned_temp_files)
        if cost_today is not None and cost_today > t.media_cost_per_day:
            add("cost_spike", CRITICAL, f"Picture and video spending today is ${cost_today:.2f}.",
                "Check for a loop or a large campaign; lower budgets or switch the provider off (cost runaway runbook).",
                cost_today, t.media_cost_per_day)
    drive = snapshot.get("drive")
    if drive:
        if drive.get("revoked_connections", 0) >= t.revoked_connections:
            add("drive_revoked", CRITICAL if snapshot.company else WARNING,
                f"{drive['revoked_connections']} Google Drive connection(s) need to be connected again.",
                "Ask the Company admin to open Google Drive in Media Studio and choose Reconnect.", drive["revoked_connections"], t.revoked_connections)
        if drive.get("upload_failures", 0) >= t.upload_failures_min and drive.get("upload_failure_rate", 0.0) > t.upload_failure_rate:
            add("drive_upload_failures", CRITICAL, f"{round(drive['upload_failure_rate'] * 100)}% of Drive saves failed today.",
                "Check Google Drive status and the Drive runbook; nothing is lost while files wait in temporary storage.",
                drive["upload_failure_rate"], t.upload_failure_rate)
        if drive.get("cleanup_failures", 0) >= t.cleanup_failures:
            add("cleanup_failures", WARNING, f"{drive['cleanup_failures']} temporary-file clean-ups failed.", "Check disk space and permissions on the scratch folder.",
                drive["cleanup_failures"], t.cleanup_failures)
    publishing = snapshot.get("publishing")
    if publishing:
        if publishing.get("scheduled_overdue", 0) >= t.publish_overdue:
            add("publish_overdue", CRITICAL, f"{publishing['scheduled_overdue']} scheduled post(s) are late.",
                "Check the publishing worker and the connected account.", publishing["scheduled_overdue"], t.publish_overdue)
        if publishing.get("failed_last_24h", 0) >= t.publish_failures_24h:
            add("publish_failures", WARNING, f"{publishing['failed_last_24h']} posts failed in the last day.", "Open Publishing and read the reasons.",
                publishing["failed_last_24h"], t.publish_failures_24h)
    release = snapshot.get("release")
    if release and t.release_smoke_bad and release.get("manifest") and release.get("smoke_status") not in ("passed", "unknown"):
        add("release_smoke", CRITICAL, "The last release did not pass its smoke test.", "Roll back or fix forward (release runbook).")
    return out


def evaluate_leads(health: dict | None, scope: str = "platform", t: Thresholds | None = None) -> list[Alert]:
    """Lead discovery failures (Lead Agent LA3). ``health`` comes from ``leadstats.report.health`` for one Company,
    or ``{"paused_sources": [...]}`` for the platform. Counts and source names only, never lead or customer content."""
    t = t or Thresholds()
    out: list[Alert] = []
    health = health or {}
    for item in health.get("paused_sources") or []:
        out.append(Alert(f"source_paused_{item['provider']}", WARNING,
                         f"Lead searches to {item['provider']} are paused after repeated failures.",
                         "Check the provider's status page and its key in Platform Settings; searches resume on their own.",
                         scope, float(item.get("failures", 0)), 0.0))
    for item in health.get("yield_drops") or []:
        out.append(Alert(f"yield_drop_{item['source']}", WARNING,
                         f"The latest run of {item['source']} found no leads, but it usually finds about {item['baseline']:g} per run.",
                         "Open Sales Analytics, Source Analytics, and check the failed searches; the source may have changed.",
                         scope, 0.0, float(item.get("baseline", 0))))
    dead = int(health.get("dead_letters") or 0)
    if dead >= t.lead_dead_letters:
        out.append(Alert("lead_dead_letters", WARNING, f"{dead} lead searches failed and are waiting for a retry.",
                         "Open Sales Analytics, Source Analytics, Failed searches, and retry them.", scope, dead,
                         t.lead_dead_letters))
    return out


# ----------------------------------------------------------------------------------------------- delivery


def deliver(alerts: list[Alert], now: float | None = None, *, cache=None, log_error: Callable | None = None,
            notify: Callable | None = None) -> list[Alert]:
    """Write new alerts to Error Log and notify System Managers. Returns the alerts actually written (not repeats)."""
    if cache is None or log_error is None:
        import frappe

        cache = cache or frappe.cache
        log_error = log_error or (lambda title, message: frappe.log_error(title=title, message=message))
    notify = notify or _notify_system_managers
    written = []
    for alert in alerts:
        marker = f"rsa_alert:{alert.key}"
        if cache.get_value(marker):
            continue
        cache.set_value(marker, 1, expires_in_sec=DEDUP_SECONDS)
        title = f"Sales Agent alert: {alert.code} ({alert.scope})"[:140]
        log_error(title, f"{alert.message}\nWhat to do: {alert.action}\nValue {alert.value} (limit {alert.threshold})")
        notify(alert)
        written.append(alert)
    return written


def _notify_system_managers(alert: Alert) -> None:
    import frappe

    users = frappe.get_all("Has Role", filters={"role": "System Manager", "parenttype": "User"}, pluck="parent")
    for user in sorted({u for u in users if u not in ("Administrator", "Guest")}):
        frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Alert", "subject": alert.message[:140],
                        "email_content": alert.action}).insert(ignore_permissions=True)


def _cost_today() -> float:
    import frappe

    row = frappe.db.sql("select coalesce(sum(actual_cost), 0) from `tabMedia Generation Usage` where status = 'Reconciled' "
                        "and ifnull(row_type, 'Usage') != 'Metric' and creation > (now() - interval 1 day)")
    return float(row[0][0] or 0)


def check(now: float | None = None) -> list[dict]:
    """Scheduled entry point. Never raises: a broken alert check must not hide behind a failing scheduler job."""
    try:
        import frappe

        stamp = time.time() if now is None else now
        thresholds = thresholds_from(frappe.conf.get("rsa_alert_thresholds"))
        platform = collect(None, stamp)
        alerts = evaluate(platform, thresholds, cost_today=_safe(_cost_today))
        for company in _companies_with_drive():
            alerts += evaluate(collect(company, stamp), thresholds)
        alerts += _lead_alerts(thresholds, stamp)
        alerts += __import__("reckon_sales_agent.observability.conversations", fromlist=["check_alerts"]).check_alerts(stamp)  # Conversations (CA5)
        written = deliver(alerts, stamp)
        frappe.db.commit()
        return [{"code": a.code, "scope": a.scope, "severity": a.severity} for a in written]
    except Exception as exc:  # noqa: BLE001
        try:
            import frappe

            frappe.log_error(title="Sales Agent alert check failed", message=type(exc).__name__)
        except Exception:  # noqa: BLE001
            pass
        return []


def _safe(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return None


def _companies_with_drive() -> list[str]:
    import frappe

    return frappe.get_all("Media Storage Connection", pluck="company", limit=2000)


def _lead_alerts(thresholds: Thresholds, now: float) -> list[Alert]:
    """Provider circuit breakers (platform) and, per Company with recent discovery, dead letters and yield drops."""
    try:
        import frappe

        from reckon_sales_agent.leadstats import breaker, report
        from reckon_sales_agent.providers.routing import FAMILIES

        alerts = evaluate_leads({"paused_sources": breaker.open_providers(list(FAMILIES), now)}, "platform", thresholds)
        companies = frappe.get_all("Sales Discovery Job", filters={"creation": [">", frappe.utils.add_days(frappe.utils.nowdate(), -30)]},
                                   pluck="company", limit=20000)
        for company in sorted(set(companies)):
            alerts += evaluate_leads(report.health(company), company, thresholds)
        return alerts
    except Exception as exc:  # noqa: BLE001 - lead alerts must not stop the other alerts
        try:
            import frappe

            frappe.log_error(title="Sales Agent lead alert check failed", message=type(exc).__name__)
        except Exception:  # noqa: BLE001
            pass
        return []
