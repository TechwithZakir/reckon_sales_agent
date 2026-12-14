"""In-memory world for the Media Studio tests: repo, budget ledger, checks, Drive, workspace, fake providers.

The repo records every call that comes from a thread other than the one that built it (Frappe's connection belongs to
one thread) and applies the same state-machine guards the DocType controllers do.
"""

from __future__ import annotations

import itertools
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from drive_fakes import MemJobs, make_world

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media.approval import can_move, can_move_job
from reckon_sales_agent.media.service import MediaSettings, MediaStudioService
from reckon_sales_agent.media.skills import SkillRegistry
from reckon_sales_agent.providers.media.fake import FakeImageProvider
from reckon_sales_agent.storage.schema import QUEUED, JobSnapshot
from reckon_sales_agent.storage.workspace import WorkspaceManager

_IDS = itertools.count(1)


def new_name(prefix):
    return f"{prefix}{next(_IDS):08d}"


class MemMediaRepo:
    def __init__(self):
        self.owner = threading.get_ident()
        self.violations: list[str] = []
        self.jobs, self.assets, self.revs, self.approvals, self.brands, self.registry = {}, {}, {}, {}, {}, []
        self.processing = MemJobs()
        self.proc_company: dict[str, str] = {}
        self.written: dict[str, set[str]] = {"job": set(), "asset": set(), "revision": set(), "approval": set(),
                                             "usage": set()}
        self.commits = 0

    def _use(self, what):
        if threading.get_ident() != self.owner:
            self.violations.append(what)

    # configuration
    def brand(self, company):
        self._use("brand")
        return self.brands.get(company)

    def registry_rows(self):
        self._use("registry")
        return list(self.registry)

    # jobs
    def create_job(self, fields):
        self._use("create_job")
        name = new_name("mgj")
        self.jobs[name] = {"name": name, "modified": time.time(), "creation": "2026-12-09 10:00:00", **fields}
        self.written["job"] |= set(fields)
        return name

    def get_job(self, name):
        self._use("get_job")
        row = self.jobs.get(name)
        return dict(row) if row else None

    def update_job(self, name, **fields):
        self._use("update_job")
        row = self.jobs[name]
        if "status" in fields and not can_move_job(row["status"], fields["status"]):
            raise ValueError(f"job {row['status']} -> {fields['status']}")
        row.update(fields)
        row["modified"] = time.time()
        self.written["job"] |= set(fields)

    def find_job_by_key(self, company, key):
        self._use("find_job_by_key")
        for row in self.jobs.values():
            if row["company"] == company and row.get("idempotency_key") == key and not row.get("parent_job"):
                return row["name"]
        return None

    def list_jobs(self, company, limit):
        self._use("list_jobs")
        rows = [dict(r) for r in self.jobs.values() if r["company"] == company and not r.get("parent_job")]
        return list(reversed(rows))[:limit]

    def children(self, parent):
        self._use("children")
        return [dict(r) for r in self.jobs.values() if r.get("parent_job") == parent]

    def find_job_by_processing(self, processing_job):
        self._use("find_job_by_processing")
        for row in self.jobs.values():
            if row.get("processing_job") == processing_job:
                return row["name"]
        return None

    def stale_jobs(self, statuses, older_than_epoch):
        self._use("stale_jobs")
        return [dict(r) for r in self.jobs.values() if r["status"] in statuses and r["modified"] < older_than_epoch]

    # processing job
    def create_processing_job(self, company, idempotency_key):
        self._use("create_processing_job")
        name = new_name("mpj")
        self.processing.rows[name] = JobSnapshot(name=name, company=company, status=QUEUED,
                                                 idempotency_key=idempotency_key)
        return name

    def processing_store(self):
        return self.processing

    def set_processing_fields(self, name, **fields):
        self._use("set_processing_fields")
        snap = self.processing.rows[name]
        for key, value in fields.items():
            setattr(snap, "folder_id" if key == "output_folder_id" else key, value)

    # assets
    def create_asset(self, fields):
        self._use("create_asset")
        name = new_name("mas")
        self.assets[name] = {"name": name, "creation": "2026-12-09 10:00:00", **fields}
        self.written["asset"] |= set(fields)
        return name

    def get_asset(self, name):
        self._use("get_asset")
        row = self.assets.get(name)
        return dict(row) if row else None

    def update_asset(self, name, **fields):
        self._use("update_asset")
        row = self.assets[name]
        if "approval_status" in fields and fields["approval_status"] != row["approval_status"] \
                and not can_move(row["approval_status"], fields["approval_status"]):
            raise ValueError("asset transition")
        row.update(fields)
        self.written["asset"] |= set(fields)

    def list_assets(self, company, campaign, approval_status, limit):
        self._use("list_assets")
        rows = [dict(r) for r in self.assets.values() if r["company"] == company
                and (not campaign or r.get("campaign") == campaign)
                and (not approval_status or r["approval_status"] == approval_status)]
        return rows[:limit]

    def create_revision(self, fields):
        self._use("create_revision")
        key = (fields["asset"], fields["revision"])
        if key in self.revs:
            raise ValueError("duplicate revision")
        self.revs[key] = dict(fields)
        self.written["revision"] |= set(fields)

    def get_revision(self, asset, revision):
        self._use("get_revision")
        row = self.revs.get((asset, int(revision)))
        return dict(row) if row else None

    def revisions(self, asset):
        self._use("revisions")
        return [dict(r) for (a, _n), r in sorted(self.revs.items()) if a == asset]

    def next_revision(self, asset):
        self._use("next_revision")
        return max([n for (a, n) in self.revs if a == asset] or [0]) + 1

    def update_revision(self, asset, revision, **fields):
        self._use("update_revision")
        row = self.revs[(asset, int(revision))]
        if "approval_status" in fields and fields["approval_status"] != row["approval_status"]:
            if not can_move(row["approval_status"], fields["approval_status"]):
                raise ValueError(f"revision {row['approval_status']} -> {fields['approval_status']}")
            if fields["approval_status"] == "approved":
                assert row["quality_status"] != "failed"
                assert (asset, int(revision)) in self.approvals and self.approvals[(asset, int(revision))]["decision"] == "approve"
        if row.get("drive_file_id") and fields.get("drive_file_id") not in (None, row["drive_file_id"]):
            raise ValueError("drive id is immutable")
        row.update(fields)
        self.written["revision"] |= set(fields)

    def known_hashes(self, company):
        self._use("known_hashes")
        return {r["checksum_sha256"] for r in self.revs.values() if r["company"] == company}

    def known_phashes(self, company):
        self._use("known_phashes")
        return {r["perceptual_hash"] for r in self.revs.values() if r["company"] == company and r.get("perceptual_hash")}

    def find_asset_by_drive_file(self, company, drive_file_id):
        self._use("find_asset_by_drive_file")
        for row in self.assets.values():
            if row["company"] == company and row.get("drive_file_id") == drive_file_id:
                return dict(row)
        return None

    def add_approval(self, fields):
        self._use("add_approval")
        key = (fields["asset"], fields["revision"])
        if key in self.approvals:
            raise ValidationFailed("A decision was already made for this version.", "duplicate approval")
        self.approvals[key] = dict(fields)
        self.written["approval"] |= set(fields)

    def get_approval(self, asset, revision):
        self._use("get_approval")
        row = self.approvals.get((asset, int(revision)))
        return dict(row) if row else None

    def commit(self):
        self._use("commit")
        self.commits += 1

    def rollback(self):
        self._use("rollback")


class MemBudgetStore:
    def __init__(self, repo: MemMediaRepo):
        self.repo, self._rows, self._lock = repo, {}, threading.RLock()

    @contextmanager
    def lock(self, company):
        with self._lock:
            yield

    def rows(self, company, period):
        self.repo._use("usage.rows")
        return [r for r in self._rows.values() if r.company == company and r.period == period
                and r.row_type != "Metric"]

    def metric_rows(self, company, period):
        self.repo._use("usage.metric_rows")
        return [r for r in self._rows.values() if r.company == company and r.period == period
                and r.row_type == "Metric"]

    def add(self, row):
        self.repo._use("usage.add")
        row.name = new_name("mgu")
        self._rows[row.name] = row
        self.repo.written["usage"] |= {"company", "job", "period", "status", "provider", "model", "category", "quantity",
                                       "unit", "estimated_cost", "actual_cost", "currency"}
        return row.name

    def get(self, name):
        self.repo._use("usage.get")
        return self._rows.get(name)

    def update(self, name, **fields):
        self.repo._use("usage.update")
        row = self._rows[name]
        for key, value in fields.items():
            setattr(row, key, value)


class FakeChecks:
    """users: name -> (company, role) with role manager (may approve) or user (may generate and view)."""

    def __init__(self):
        self.users = {}
        self.entitled_companies = set()
        self.active = set()

    def add_company(self, company):
        self.entitled_companies.add(company)
        self.active.add(company)

    def company_active(self, company):
        return company in self.active

    def entitled(self, company):
        return company in self.entitled_companies

    def user_can(self, company, user, action):
        entry = self.users.get(user)
        if not entry or entry[0] != company:
            return False
        return action != "approve" or entry[1] == "manager"


class ProviderBook:
    """Hands out FakeImageProviders per model key, with scripted failures."""

    def __init__(self):
        self.failures: dict[str, list[Exception]] = {}
        self.made: list[FakeImageProvider] = []
        self.calls: list[str] = []

    def __call__(self, entry):
        self.calls.append(entry.key)
        provider = FakeImageProvider(entry.spec.model, entry.price_per_image(), self.failures.setdefault(entry.key, []))
        self.made.append(provider)
        return provider


class World:
    def __init__(self, companies=("acme", "beta"), allow_fake=False, llm=None, settings=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = MemMediaRepo()
        self.budget = MemBudgetStore(self.repo)
        self.checks = FakeChecks()
        for company in companies:
            self.checks.add_company(company)
            self.checks.users[f"mgr@{company}"] = (company, "manager")
            self.checks.users[f"usr@{company}"] = (company, "user")
        self.storage, self.conn, self.folders, self.drives, self.clock = make_world(companies)
        for company in companies:
            self.storage.select_root(company)
        self.workspaces = WorkspaceManager(Path(self.tmp.name) / "scratch")
        self.providers = ProviderBook()
        self.queue: list[tuple[str, str]] = []
        self.errors: list[tuple[str, str]] = []
        self.now = 1_800_000_000.0
        self.service = MediaStudioService(
            self.repo, self.checks, self.budget, self.storage, self.workspaces, self.providers, SkillRegistry(),
            lambda job, kind: self.queue.append((job, kind)), llm=llm,
            settings=settings or MediaSettings(allow_fake=allow_fake, min_side=16), now=lambda: self.now,
            log_error=lambda title, exc: self.errors.append((title, type(exc).__name__)))

    def cleanup(self):
        self.tmp.cleanup()

    def run_queue(self):
        done = []
        while self.queue:
            job, kind = self.queue.pop(0)
            done.append((job, kind, self.service.run_generation(job) if kind == "generate"
                         else self.service.run_upload(job)))
        return done
