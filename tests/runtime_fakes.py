"""In-memory ports for the runtime tests (no bench, no Frappe)."""
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.runtime.checkpointer import MemoryThreadStore  # noqa: E402


class ThreadCheckedStore(MemoryThreadStore):
    """Checkpoint store that records any use from a thread other than the one that owns the DB connection."""

    def __init__(self):
        super().__init__()
        self.owner = threading.get_ident()
        self.violations = []

    def _use(self, what):
        if threading.get_ident() != self.owner:
            self.violations.append(what)

    def load(self, tenant_id, thread_id):
        self._use('load')
        return super().load(tenant_id, thread_id)

    def save(self, tenant_id, thread_id, payload):
        self._use('save')
        super().save(tenant_id, thread_id, payload)

    def delete(self, tenant_id, thread_id):
        self._use('delete')
        super().delete(tenant_id, thread_id)
from reckon_sales_agent.runtime.execution import ExecutionService  # noqa: E402


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class WorkerKilled(BaseException):
    """Simulates the worker process dying: not an Exception, so nothing in the service swallows it."""


class FakeRepo:
    """Stands in for frappe.db: one connection that only the creating thread may use (like Frappe's)."""

    def __init__(self):
        self.owner = threading.get_ident()
        self.violations = []
        self.broken = False  # simulates a dead MySQL connection: everything fails until reconnect()
        self.reconnects = 0
        self.rows = {}
        self.commits = 0
        self.errors = []

    def _use(self, what):
        if threading.get_ident() != self.owner:
            self.violations.append(what)
        if self.broken:
            raise ConnectionError("Lost connection to MySQL server during query")

    def reconnect(self):
        self.reconnects += 1
        self.broken = False

    def create(self, fields):
        self._use('create')
        name = f"AEX-{len(self.rows) + 1:04d}"
        self.rows[name] = {"name": name, "heartbeat": None, "started_epoch": None, "cancel_requested": 0,
                           "iteration_count": 0, "actual_cost": 0, "pending_decision": None, **fields}
        return name

    def get(self, name):
        self._use('get')
        row = self.rows.get(name)
        return dict(row) if row else None

    def update(self, name, **fields):
        self._use('update')
        self.rows[name].update(fields)

    def find_by_key(self, company, key):
        self._use('find_by_key')
        for row in self.rows.values():
            if row["company"] == company and row.get("idempotency_key") == key:
                return row["name"]

    def list_running_stale(self, before):
        self._use('list_running_stale')
        return [dict(r) for r in self.rows.values() if r["status"] == "running" and (r["heartbeat"] or 0) < before]

    def list_queued_stale(self, before):
        self._use('list_queued_stale')
        return [dict(r) for r in self.rows.values() if r["status"] == "queued" and r.get("queued_at", 0) < before
                and r.get("stale_queue")]

    def list_waiting_expired(self, now):
        self._use('list_waiting_expired')
        return [dict(r) for r in self.rows.values()
                if r["status"] == "waiting_approval" and (r.get("approval_expires") or now + 1) < now]

    def list_runs(self, company, status=None, since=None, limit=50, start=0):
        self._use('list_runs')
        rows = [dict(r) for r in self.rows.values() if (company is None or r["company"] == company)
                and (status is None or r["status"] == status) and (since is None or r.get("created_epoch", since) >= since)]
        return rows[::-1][start:start + limit]

    def commit(self):
        self._use('commit')
        self.commits += 1

    def rollback(self):
        self._use('rollback')
        pass

    def log_error(self, title, execution_id):
        self._use('log_error')
        self.errors.append((title, execution_id))


class FakeChecks:
    def __init__(self):
        self.active = True
        self.subscribed = True
        self.budget = True
        self.media_budget = True
        self.kill = False
        self.denied = set()  # (user, action) or user

    def company_active(self, company):
        return self.active

    def entitled(self, company):
        return self.subscribed

    def user_can(self, company, user, action):
        return user not in self.denied and (user, action) not in self.denied

    def budget_available(self, company):
        return self.budget

    def kill_switch(self, company):
        return self.kill

    def media_budget_available(self, company, amount):
        return self.media_budget


class Harness:
    def __init__(self, runners=None, **kwargs):
        self.repo, self.checks, self.store, self.clock = FakeRepo(), FakeChecks(), ThreadCheckedStore(), Clock()
        self.queue = []
        self.runners = runners or {}
        self.kwargs = kwargs
        self.sleeps = []
        self.service = self.new_service()

    def new_service(self):  # a "restarted worker": fresh service, same database and checkpoint store
        return ExecutionService(self.repo, self.checks, lambda i, k: self.queue.append((i, k)), self.store,
                                now=self.clock, sleep=self.sleeps.append, runners=self.runners, **self.kwargs)

    def create(self, tasks, company="Acme", user="ann@acme.test", **kw):
        return self.service.create(company, user, "Do the work", tasks, **kw)
