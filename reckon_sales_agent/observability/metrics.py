"""Typed metrics registry (design 16.1 to 16.5).

``collect()`` returns an ``OpsSnapshot``. Each section is produced by a *provider*: a small function registered under a
name. The built-in providers import the owning module lazily, so this module loads (and its tests run) without Frappe
and without the other sessions' code; a provider that cannot be imported or that raises is recorded as
``available = False`` with only the exception class name, and the rest of the snapshot is still returned.

Scope. A snapshot is either platform-wide (``company=None``, System Managers and the scheduler) or for one Company
(managers). A provider that cannot filter by Company is left out of a Company snapshot, so one tenant never sees site
totals (queue depth, other tenants' cost).
"""

from __future__ import annotations

import importlib
import inspect
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_NAME = "release_manifest.json"
SECTIONS = ("runtime", "media", "video", "publishing", "queue", "database", "drive", "conversations", "release")


@dataclass
class Section:
    """One block of the snapshot. ``data`` is plain numbers and short strings only."""
    name: str
    available: bool = True
    scope: str = "platform"            # "company" when the numbers were filtered to one Company
    data: dict[str, Any] = field(default_factory=dict)
    note: str = ""                     # plain-language reason when not available


@dataclass
class OpsSnapshot:
    generated_at: float
    company: str | None
    sections: dict[str, Section] = field(default_factory=dict)

    def get(self, name: str) -> dict[str, Any]:
        section = self.sections.get(name)
        return section.data if section and section.available else {}

    def to_dict(self) -> dict[str, Any]:
        return {"generated_at": self.generated_at, "company": self.company,
                "sections": {n: {"available": s.available, "scope": s.scope, "note": s.note, "data": s.data}
                             for n, s in self.sections.items()}}


@dataclass(frozen=True)
class Provider:
    name: str
    fn: Callable[..., dict]
    company_scoped: bool               # True when ``fn`` accepts ``company=`` and filters by it


class Registry:
    def __init__(self) -> None:
        self._providers: dict[str, Provider] = {}

    def register(self, name: str, fn: Callable[..., dict], company_scoped: bool = False) -> None:
        self._providers[name] = Provider(name, fn, company_scoped)

    def names(self) -> list[str]:
        return list(self._providers)

    def collect(self, company: str | None = None, now: float | None = None) -> OpsSnapshot:
        stamp = time.time() if now is None else now
        snapshot = OpsSnapshot(generated_at=stamp, company=company)
        for name, provider in self._providers.items():
            if company and not provider.company_scoped:
                snapshot.sections[name] = Section(name, available=False, scope="company",
                                                  note="Shown to platform administrators only.")
                continue
            try:
                kwargs = {"company": company} if company and provider.company_scoped else {}
                data = provider.fn(**kwargs)
                snapshot.sections[name] = Section(name, True, "company" if company else "platform", _plain(data))
            except Exception as exc:  # noqa: BLE001 - one broken source never blanks the dashboard
                snapshot.sections[name] = Section(name, available=False, scope="company" if company else "platform",
                                                  note=f"Not available right now ({type(exc).__name__}).")
        return snapshot


def _plain(value: Any) -> Any:
    """Keep only JSON-friendly values so a snapshot can never carry an object, a secret holder or a file handle."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value][:200]
    if isinstance(value, (int, float, str, bool)) or value is None:
        return value
    return str(type(value).__name__)


# ----------------------------------------------------------------------------------------------- lazy providers

def _lazy(module: str, function: str) -> Callable[..., dict]:
    def call(**kwargs):
        fn = getattr(importlib.import_module(module), function)
        if "company" in kwargs and "company" not in inspect.signature(fn).parameters:
            kwargs.pop("company")
        return fn(**kwargs)

    call.__name__ = f"{module}.{function}"
    return call


def _accepts_company(module: str, function: str) -> bool:
    """Whether the (possibly absent) function takes ``company``; decided from its signature at registration time."""
    try:
        fn = getattr(importlib.import_module(module), function)
        return "company" in inspect.signature(fn).parameters
    except Exception:  # noqa: BLE001 - absent module: treated as platform-only until it exists
        return False


def release_snapshot(path: Path | None = None, now: float | None = None) -> dict:
    """Release metrics (16.5) from the manifest ``scripts/release.sh`` writes next to the app: version, commit sha,
    deployment time, migration and smoke-test status. No manifest (a developer checkout) is reported, not an error."""
    target = path or APP_ROOT / MANIFEST_NAME
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"manifest": False, "version": _version(), "commit": "", "deployed_at": "", "migration_status": "unknown",
                "smoke_status": "unknown", "known_good_commit": "", "age_hours": None}
    except (OSError, ValueError):
        return {"manifest": False, "version": _version(), "commit": "", "deployed_at": "", "migration_status": "unreadable",
                "smoke_status": "unknown", "known_good_commit": "", "age_hours": None}
    deployed = str(raw.get("deployed_at") or "")[:40]
    age = None
    epoch = raw.get("deployed_epoch")
    if isinstance(epoch, (int, float)):
        age = round(max((time.time() if now is None else now) - float(epoch), 0) / 3600, 1)
    return {"manifest": True, "version": str(raw.get("version") or _version())[:40], "commit": str(raw.get("commit") or "")[:40],
            "deployed_at": deployed, "migration_status": str(raw.get("migration_status") or "unknown")[:20],
            "smoke_status": str(raw.get("smoke_status") or "unknown")[:20],
            "known_good_commit": str(raw.get("known_good_commit") or "")[:40], "age_hours": age}


def _version() -> str:
    try:
        text = (APP_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        return "unknown"
    try:
        try:
            import tomllib
        except ModuleNotFoundError:  # Python 3.10
            import tomli as tomllib  # type: ignore[no-redef]
        return str(tomllib.loads(text)["project"]["version"])
    except Exception:  # noqa: BLE001
        found = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
        return found.group(1) if found else "unknown"


# ----------------------------------------------------------------------------------------------- queue and database


def summarise_queues(rows: list[dict], now: float) -> dict:
    """Pure: ``rows`` = [{"name", "count", "oldest_epoch" (None if empty), "failed"}] from RQ. Queue depth and age (16.1)."""
    queues, depth, failed, oldest = {}, 0, 0, 0.0
    for row in rows:
        count, bad = int(row.get("count") or 0), int(row.get("failed") or 0)
        age = max(now - float(row["oldest_epoch"]), 0.0) if row.get("oldest_epoch") and count else 0.0
        queues[str(row["name"])] = {"depth": count, "oldest_age_seconds": round(age), "failed": bad}
        depth, failed, oldest = depth + count, failed + bad, max(oldest, age)
    return {"queues": queues, "depth": depth, "oldest_age_seconds": round(oldest), "failed_jobs": failed}


def queue_snapshot() -> dict:
    """RQ queues of this bench (Redis), read through Frappe's own helper. Platform-wide by nature."""
    from frappe.utils.background_jobs import (
        get_queues,  # unverified on a bench: see docs/runbooks/observability.md
    )

    rows = []
    for queue in get_queues():
        jobs = queue.get_jobs(0, 1)
        oldest = jobs[0].enqueued_at.timestamp() if jobs and getattr(jobs[0], "enqueued_at", None) else None
        rows.append({"name": queue.name.split(":")[-1], "count": queue.count, "oldest_epoch": oldest,
                     "failed": queue.failed_job_registry.count})
    return summarise_queues(rows, time.time())


DB_ERROR_MARKERS = ("OperationalError", "InternalError", "Deadlock", "Lock wait timeout", "MySQL server has gone away",
                    "Too many connections", "QueryTimeoutError")


def summarise_errors(titles: list[str]) -> dict:
    """Pure: Error Log titles/methods from the last hour -> DB error and worker failure counts (16.1)."""
    db = sum(1 for t in titles if any(marker.lower() in t.lower() for marker in DB_ERROR_MARKERS))
    worker = sum(1 for t in titles if "run_" in t or "worker" in t.lower() or "background job" in t.lower())
    return {"errors_last_hour": len(titles), "database_errors_last_hour": db, "worker_failures_last_hour": worker}


def database_snapshot() -> dict:
    import frappe

    rows = frappe.db.sql("select ifnull(method, ''), ifnull(left(error, 300), '') from `tabError Log` "
                         "where creation > (now() - interval 1 hour) limit 500")
    return summarise_errors([f"{method} {error}" for method, error in rows])


# ----------------------------------------------------------------------------------------------- Drive (16.4)


def summarise_drive(connections: list[dict], jobs: list[dict]) -> dict:
    """Pure: Media Storage Connection rows and Media Processing Job rows -> Drive health numbers."""
    states = {"connected": 0, "revoked": 0, "expired": 0, "other": 0}
    for row in connections:
        key = str(row.get("status") or "").lower()
        states[key if key in states else "other"] += 1
    failed = [j for j in jobs if str(j.get("status") or "").lower() == "failed"]
    return {"connections": states, "revoked_connections": states["revoked"] + states["expired"],
            "upload_jobs": len(jobs), "upload_failures": len(failed),
            "upload_failure_rate": round(len(failed) / len(jobs), 4) if jobs else 0.0,
            "verification_failures": sum(1 for j in failed if "verif" in str(j.get("error_code") or "").lower()),
            "cleanup_failures": sum(1 for j in jobs if int(j.get("cleanup_failed") or 0))}


def drive_snapshot(company: str | None = None, hours: int = 24) -> dict:
    import frappe

    filters = {"company": company} if company else {}
    connections = frappe.get_all("Media Storage Connection", filters=filters, fields=["status"], limit=2000)
    since = frappe.utils.add_to_date(None, hours=-hours)
    jobs = frappe.get_all("Media Processing Job", filters={**filters, "modified": [">", since]},
                          fields=["status", "error_code"], limit=5000)
    return summarise_drive(connections, jobs)


# ----------------------------------------------------------------------------------------------- default registry


def default_registry() -> Registry:
    registry = Registry()
    registry.register("runtime", _lazy("reckon_sales_agent.runtime.observability", "metrics_snapshot"),
                      _accepts_company("reckon_sales_agent.runtime.observability", "metrics_snapshot"))
    registry.register("media", _lazy("reckon_sales_agent.media.metrics", "media_metrics_snapshot"),
                      _accepts_company("reckon_sales_agent.media.metrics", "media_metrics_snapshot"))
    registry.register("video", _lazy("reckon_sales_agent.media.video.metrics", "video_metrics_snapshot"),
                      _accepts_company("reckon_sales_agent.media.video.metrics", "video_metrics_snapshot"))
    registry.register("publishing", _lazy("reckon_sales_agent.media.publishing.service", "publishing_metrics_snapshot"),
                      _accepts_company("reckon_sales_agent.media.publishing.service", "publishing_metrics_snapshot"))
    registry.register("queue", queue_snapshot)
    registry.register("database", database_snapshot)
    registry.register("drive", drive_snapshot, company_scoped=True)
    registry.register("conversations", _lazy("reckon_sales_agent.observability.conversations", "conversation_snapshot"),
                      company_scoped=True)
    registry.register("release", release_snapshot)
    return registry


def collect(company: str | None = None, now: float | None = None, registry: Registry | None = None) -> OpsSnapshot:
    return (registry or default_registry()).collect(company, now)


def collect_plain(company: str | None = None) -> dict:
    """The same snapshot as plain data (what `bench execute` can print as JSON)."""
    return collect(company).to_dict()
