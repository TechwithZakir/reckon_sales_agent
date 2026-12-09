"""In-memory ports for the runtime tests (no bench, no Frappe)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.runtime.checkpointer import MemoryThreadStore  # noqa: E402
from reckon_sales_agent.runtime.execution import ExecutionService  # noqa: E402


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class WorkerKilled(BaseException):
    """Simulates the worker process dying: not an Exception, so nothing in the service swallows it."""


class FakeRepo:
    def __init__(self):
        self.rows = {}
        self.commits = 0
        self.errors = []

    def create(self, fields):
        name = f"AEX-{len(self.rows) + 1:04d}"
        self.rows[name] = {"name": name, "heartbeat": None, "started_epoch": None, "cancel_requested": 0,
                           "iteration_count": 0, "actual_cost": 0, "pending_decision": None, **fields}
        return name

    def get(self, name):
        row = self.rows.get(name)
        return dict(row) if row else None

    def update(self, name, **fields):
        self.rows[name].update(fields)

    def find_by_key(self, company, key):
        for row in self.rows.values():
            if row["company"] == company and row.get("idempotency_key") == key:
                return row["name"]

    def list_running_stale(self, before):
        return [dict(r) for r in self.rows.values() if r["status"] == "running" and (r["heartbeat"] or 0) < before]

    def list_queued_stale(self, before):
        return [dict(r) for r in self.rows.values() if r["status"] == "queued" and r.get("queued_at", 0) < before
                and r.get("stale_queue")]

    def list_waiting_expired(self, now):
        return [dict(r) for r in self.rows.values()
                if r["status"] == "waiting_approval" and (r.get("approval_expires") or now + 1) < now]

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass

    def log_error(self, title, execution_id):
        self.errors.append((title, execution_id))


class FakeChecks:
    def __init__(self):
        self.active = True
        self.subscribed = True
        self.budget = True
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


class Harness:
    def __init__(self, runners=None, **kwargs):
        self.repo, self.checks, self.store, self.clock = FakeRepo(), FakeChecks(), MemoryThreadStore(), Clock()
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
