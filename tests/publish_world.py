"""In-memory world for the publishing tests: Media Studio world (repo, Drive, checks, workspace) + publication repo,
policy and channels. No bench."""

from __future__ import annotations

import itertools
import threading
from contextlib import contextmanager

from canva_world import CanvaWorld

from reckon_sales_agent.media.publishing import states as st
from reckon_sales_agent.media.publishing.channels import FakeChannel
from reckon_sales_agent.media.publishing.service import PublishingService

_IDS = itertools.count(1)


class MemPublications:
    def __init__(self, clock):
        self.rows: dict[str, dict] = {}
        self.clock = clock
        self.lock = threading.RLock()
        self.commits = 0

    def create(self, fields):
        name = f"mp{next(_IDS):06d}"
        self.rows[name] = {"name": name, "creation": self.clock(), "modified": self.clock(), "scheduled_for": None,
                           "error": "", "outcome_unknown": 0, "attempts": 0, "approved_by": "", "approved_on": 0,
                           "approval_fingerprint": "", "external_id": "", "external_url": "", "last_attempt_at": 0,
                           "link_url": "", "alt_text": "", **fields}
        return name

    def get(self, name):
        row = self.rows.get(name)
        return dict(row) if row else None

    def update(self, name, **fields):
        row = self.rows[name]
        if "status" in fields and fields["status"] != row["status"] and not st.can_move(row["status"], fields["status"]):
            raise ValueError(f"publication {row['status']} -> {fields['status']}")
        row.update(fields)
        row["modified"] = self.clock()

    def find_active_by_key(self, company, key):
        for row in self.rows.values():
            if row["company"] == company and row["idempotency_key"] == key and row["status"] in st.ACTIVE:
                return dict(row)
        return None

    def claim(self, name, from_statuses, now):
        with self.lock:
            row = self.rows[name]
            if row["status"] not in from_statuses:
                return False
            row.update(status="publishing", attempts=row["attempts"] + 1, last_attempt_at=now, modified=now)
            return True

    def list(self, company, status, asset, limit):
        return [dict(r) for r in self.rows.values() if r["company"] == company and (not status or r["status"] == status)
                and (not asset or r["asset"] == asset)][:limit]

    def due(self, now, limit):
        return [dict(r) for r in self.rows.values() if r["status"] == "scheduled" and r["scheduled_for"] and r["scheduled_for"] <= now]

    def stale_publishing(self, older_than_epoch):
        return [dict(r) for r in self.rows.values() if r["status"] == "publishing" and r["modified"] < older_than_epoch]

    def count_since(self, company, channel, since_epoch):
        return len([r for r in self.rows.values() if r["company"] == company and r["channel"] == channel
                    and r["status"] in ("publishing", "published") and r["last_attempt_at"] >= since_epoch])

    def rows_for_metrics(self, company):
        return [dict(r) for r in self.rows.values() if not company or r["company"] == company]

    @contextmanager
    def locked(self, key):
        with self.lock:
            yield

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


class MemPolicy:
    def __init__(self):
        self.kill: set[str] = set()
        self.enabled = True
        self.limit = 25

    def kill_switch(self, company):
        return company in self.kill

    def publishing_enabled(self, company):
        return self.enabled

    def daily_limit(self, company, channel):
        return self.limit


class MemChannels:
    """One FakeChannel per (company, channel); accounts: set of (company, channel, account)."""

    def __init__(self):
        self.accounts: set[tuple[str, str, str]] = set()
        self.channels: dict[tuple[str, str], FakeChannel] = {}

    def channel(self, company, channel) -> FakeChannel:
        return self.channels.setdefault((company, channel), FakeChannel())

    def account_ok(self, company, channel, account):
        return channel == st.FAKE_CHANNEL or (company, channel, account) in self.accounts

    def channel_for(self, company, channel, account):
        return self.channel(company, channel)


class PublishWorld(CanvaWorld):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.pubs = MemPublications(lambda: self.now)
        self.policy, self.chans = MemPolicy(), MemChannels()
        self.enqueued: list[tuple[str, float]] = []
        self.logged: list[tuple[str, str]] = []
        for company in ("acme", "beta"):
            self.chans.accounts.add((company, "LinkedIn", f"{company}-li"))
            self.chans.accounts.add((company, "Facebook Page", f"{company}-fb"))
        self.pub = PublishingService(self.pubs, self.repo, self.checks, self.storage, self.workspaces, self.chans,
                                     self.policy, lambda name, delay: self.enqueued.append((name, delay)),
                                     allow_fake=True, clock=lambda: self.now,
                                     log_error=lambda title, exc: self.logged.append((title, type(exc).__name__)))

    def approve_revision(self, asset, revision=1, by="mgr@acme", company="acme"):
        self.repo.add_approval({"company": company, "asset": asset, "revision": revision, "decision": "approve",
                                "decided_by": by, "decided_on": self.now})
        # the media service moves the version to approved in the same step

    def seed_approved(self, company="acme"):
        asset, rev = self.seed_revision(company, approved=True)
        self.approve_revision(asset, rev, f"mgr@{company}", company)
        return asset, rev

    def run_all(self):
        out = []
        while self.enqueued:
            name, _delay = self.enqueued.pop(0)
            out.append(self.pub.run_publication(name))
        return out


def new_publish_world(test, **kwargs) -> PublishWorld:
    world = PublishWorld(**kwargs)
    test.addCleanup(world.cleanup)
    return world
