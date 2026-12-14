"""In-memory world for the Canva backend tests: Media Studio world + Drive + fake Canva + Canva repos. No bench."""

from __future__ import annotations

import itertools
import threading
from contextlib import contextmanager

from drive_fakes import Clock
from media_world import World

from reckon_sales_agent.contracts.canva import CanvaSettings
from reckon_sales_agent.media.canva.credentials import REQUIRED_SCOPES, CanvaCredentials
from reckon_sales_agent.media.canva.deps import CanvaDeps
from reckon_sales_agent.media.canva.oauth import CanvaOAuth
from reckon_sales_agent.media.canva.ports import CanvaRecord
from reckon_sales_agent.media.canva.service import CanvaServiceImpl
from reckon_sales_agent.providers.canva import CanvaNeedsReconnect
from reckon_sales_agent.providers.canva_fake import FakeCanvaClient, tiny_png
from reckon_sales_agent.storage.schema import TokenSet

_IDS = itertools.count(1)
SECRET = "unit-test-secret"


class MemCanvaConnections:
    def __init__(self):
        self.rows: dict[str, CanvaRecord] = {}
        self.lock = threading.RLock()
        self.commits = 0
        self.persisted: list[tuple[str, str]] = []      # (refresh token, access token) in the order they were saved
        self.errors: dict[str, str] = {}

    def get(self, company):
        row = self.rows.get(company)
        return CanvaRecord(row.company, row.state, row.account_label, row.tokens) if row else None

    def save_tokens(self, company, tokens, connected_by, account_label):
        self.rows[company] = CanvaRecord(company, "connected", account_label, tokens)
        self.persisted.append((tokens.refresh_token, tokens.access_token))

    def update_tokens(self, company, tokens):
        self.rows[company].tokens = tokens
        self.persisted.append((tokens.refresh_token, tokens.access_token))

    def set_state(self, company, state, error=""):
        self.rows[company].state = state
        self.errors[company] = error

    def clear(self, company):
        self.rows[company] = CanvaRecord(company, "not_connected", "", None)

    @contextmanager
    def locked(self, company):
        with self.lock:
            yield

    def commit(self):
        self.commits += 1


class MemDesigns:
    def __init__(self, clock):
        self.rows: dict[str, dict] = {}
        self.clock = clock

    def create(self, fields):
        name = f"cd{next(_IDS):06d}"
        self.rows[name] = {"name": name, "creation": self.clock(), "last_export_job": "", "export_format": "",
                           "export_requested_by": "", "export_started_at": 0, "exported_revision": 0, "last_error": "",
                           **fields}
        return name

    def get(self, name):
        row = self.rows.get(name)
        return dict(row) if row else None

    def update(self, name, **fields):
        self.rows[name].update(fields)
        self.rows[name]["modified"] = self.clock()

    def find_recent(self, company, asset, revision, user, since_epoch):
        for row in sorted(self.rows.values(), key=lambda r: r["creation"], reverse=True):
            if (row["company"], row["source_asset"], row["source_revision"], row["created_by"]) == (company, asset, revision, user) \
                    and row["creation"] >= since_epoch:
                return dict(row)
        return None

    def list(self, company, asset, limit):
        return [dict(r) for r in self.rows.values() if r["company"] == company and (not asset or r["source_asset"] == asset)][:limit]

    def stale_exporting(self, older_than_epoch):
        return [dict(r) for r in self.rows.values() if r["status"] == "exporting"
                and r.get("modified", r["creation"]) < older_than_epoch]


class RotatingCanva:
    """A Canva token endpoint that enforces single-use refresh tokens."""

    def __init__(self, clock):
        self.clock, self.spent, self.count, self.fail = clock, set(), 0, None

    def refresh(self, tokens):
        if self.fail:
            raise self.fail
        if tokens.refresh_token in self.spent:
            raise CanvaNeedsReconnect("reconnect", "invalid_grant")
        self.spent.add(tokens.refresh_token)
        self.count += 1
        return TokenSet(f"access-{self.count}", f"refresh-{self.count}", self.clock() + 14400, tokens.scopes, tokens.account)


class CanvaWorld(World):
    def __init__(self, companies=("acme", "beta"), poll_seconds=0.0, settings=None, polls_before_ready=0):
        super().__init__(companies)
        self.cclock = Clock(2_000_000.0)
        self.canva = FakeCanvaClient(polls_before_ready)
        self.conns, self.designs = MemCanvaConnections(), MemDesigns(self.cclock)
        self.rotator = RotatingCanva(self.cclock)
        for company in companies:
            self.conns.rows[company] = CanvaRecord(company, "connected", "Ann", TokenSet(
                "access-0", "refresh-0", self.cclock.now + 3600, REQUIRED_SCOPES, "Ann"))
        self.credentials = CanvaCredentials(self.conns, self.rotator.refresh, self.cclock)
        self.queue2: list[tuple[str, str]] = []
        self.deps = CanvaDeps(self.repo, self.checks, self.storage, self.workspaces, self.credentials, self.canva,
                              self.designs, lambda design, kind: self.queue2.append((design, kind)),
                              settings or CanvaSettings(), self.cclock, lambda s: setattr(self.cclock, "now", self.cclock.now + s),
                              poll_seconds=poll_seconds)
        self.nonces = {}
        self.revoked: list[str] = []
        self.oauth = CanvaOAuth(self.conns, _Nonces(), SECRET, authorization_url=lambda state, code_verifier: f"https://canva/auth?state={state}",
                                exchange_code=lambda code, code_verifier: TokenSet("a", "r", self.cclock.now + 100, REQUIRED_SCOPES),
                                revoke=self.revoked.append, account_label=lambda token: "Ann", clock=self.cclock)
        self.service = CanvaServiceImpl(self.deps, self.oauth)

    def seed_revision(self, company="acme", approved=True, data=None, asset_type="image", mime="image/png",
                      campaign="General"):
        """A Media Asset with one version saved in the company's Drive. Returns (asset, revision)."""
        import hashlib
        from pathlib import Path

        data = data or tiny_png()
        folder = self.storage.ensure_folder(company, "generated_images", campaign)
        path = Path(self.tmp.name) / f"seed{next(_IDS)}.png"
        path.write_bytes(data)
        sha = hashlib.sha256(data).hexdigest()
        file = self.storage.upload(company, str(path), folder, f"seed:{next(_IDS):06d}", mime, sha)
        asset = self.repo.create_asset({"company": company, "asset_type": asset_type, "campaign": campaign,
                                        "filename": "seed.png", "mime_type": mime, "drive_file_id": file.file_id,
                                        "checksum_sha256": sha, "current_revision": 1,
                                        "approval_status": "approved" if approved else "pending_approval"})
        self.repo.create_revision({"company": company, "asset": asset, "revision": 1, "drive_file_id": file.file_id,
                                   "approval_status": "approved" if approved else "pending_approval", "mime_type": mime,
                                   "checksum_sha256": sha, "quality_status": "passed", "size_bytes": len(data),
                                   "generation_job": "x"})
        return asset, 1

    def cleanup(self):
        super().cleanup()


class _Nonces:
    def __init__(self):
        self.rows = {}

    def put(self, nonce, payload, ttl_seconds):
        self.rows[nonce] = payload

    def pop(self, nonce):
        return self.rows.pop(nonce, None)


def new_world(test, **kwargs) -> CanvaWorld:
    world = CanvaWorld(**kwargs)
    test.addCleanup(world.cleanup)
    return world
