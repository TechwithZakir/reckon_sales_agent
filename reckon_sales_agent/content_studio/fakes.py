"""In-memory ports for tests (and for SC3/SC4 to build on). No Frappe, no network, no files.

``MemContentRepo`` applies the same rules the DocType controllers do (status values, Company on every row) so a test
catches a wrong write the real database would also refuse.
"""

from __future__ import annotations

import copy
import itertools
import threading
import time
from collections.abc import Callable, Sequence
from contextlib import contextmanager

from reckon_sales_agent.content_studio import workflow as wf
from reckon_sales_agent.content_studio.items import ContentService
from reckon_sales_agent.content_studio.ports import (
    ChannelInsights,
    CommentRow,
    Deps,
    Idea,
    IdeaRequest,
    MetricRow,
    ToneFinding,
    ToneRequest,
    ToneResult,
    VariantDraft,
    VariantRequest,
)

_IDS = itertools.count(1)
TEXT_FIELDS = {"item": ("title", "notes"), "idea": ("title", "angle", "theme"), "template": ("template_name", "body"),
               "hashtags": ("set_name",), "variant": ("caption",)}
PREFIX = {"item": "CITEM", "variant": "CVAR", "idea": "CIDEA", "template": "CTPL", "hashtags": "CTAG"}


def _match(value, wanted) -> bool:
    if isinstance(wanted, tuple):
        op, ref = wanted
        return {">=": lambda: value >= ref, "<": lambda: value < ref, "<=": lambda: value <= ref, ">": lambda: value > ref,
                "in": lambda: value in ref}[op]()
    return value == wanted


class MemContentRepo:
    def __init__(self, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.rows: dict[str, dict[str, dict]] = {k: {} for k in PREFIX}
        self.lock = threading.RLock()
        self.commits = 0
        self.rollbacks = 0

    def _name(self, kind: str) -> str:
        return f"{PREFIX[kind]}-{next(_IDS):06d}"

    def create(self, kind, fields):
        if not fields.get("company"):
            raise ValueError("company is required")
        if kind == "item" and fields.get("status") not in wf.ITEM_STATUSES:
            raise ValueError(f"item status {fields.get('status')!r}")
        if kind == "variant" and fields.get("status") not in wf.VARIANT_STATUSES:
            raise ValueError(f"variant status {fields.get('status')!r}")
        name = self._name(kind)
        now = self.clock()
        self.rows[kind][name] = copy.deepcopy({"creation": now, "modified": now, **fields, "name": name})
        return name

    def get(self, kind, name):
        row = self.rows[kind].get(name)
        return copy.deepcopy(row) if row else None

    def update(self, kind, name, /, **fields):
        row = self.rows[kind][name]
        if kind == "item" and "status" in fields and (fields["status"] not in wf.ITEM_STATUSES
                                                      or not wf.can_move_item(row["status"], fields["status"])):
            raise ValueError(f"item status {row['status']!r} -> {fields['status']!r}")
        if kind == "variant" and "status" in fields and fields["status"] not in wf.VARIANT_STATUSES:
            raise ValueError(f"variant status {fields['status']!r}")
        if "company" in fields and fields["company"] != row["company"]:
            raise ValueError("company cannot change")
        row.update(copy.deepcopy(fields))
        row["modified"] = self.clock()

    def delete(self, kind, name):
        self.rows[kind].pop(name, None)
        if kind == "item":
            for v in [n for n, r in self.rows["variant"].items() if r["item"] == name]:
                del self.rows["variant"][v]

    def find(self, kind, company, filters=None, q="", offset=0, limit=25, order="modified desc"):
        rows = [r for r in self.rows[kind].values() if r["company"] == company
                and all(_match(r.get(k), v) for k, v in (filters or {}).items())]
        if q:
            low = q.casefold()
            rows = [r for r in rows if any(low in str(r.get(f) or "").casefold() for f in TEXT_FIELDS[kind])]
        field, _, direction = order.partition(" ")
        rows.sort(key=lambda r: (r.get(field) or 0, r["name"]), reverse=direction != "asc")
        return [copy.deepcopy(r) for r in rows[offset: offset + limit]], len(rows)

    def variants_of(self, item):
        return [copy.deepcopy(r) for r in self.rows["variant"].values() if r["item"] == item]

    def calendar_rows(self, company, start, end):
        out = []
        for row in self.rows["item"].values():
            if row["company"] != company or row["status"] == "Cancelled":
                continue
            variants = self.variants_of(row["name"])
            hit = start <= (row.get("planned_at") or 0) < end or any(start <= (v.get("scheduled_for") or 0) < end for v in variants)
            if hit:
                out.append((copy.deepcopy(row), variants))
        return out

    def items_with_status(self, statuses, limit=200):
        return [copy.deepcopy(r) for r in self.rows["item"].values() if r["status"] in statuses][:limit]

    def search_item_names(self, company, q):
        low = q.casefold()
        names = {r["name"] for r in self.rows["item"].values() if r["company"] == company
                 and (low in (r.get("title") or "").casefold() or low in (r.get("notes") or "").casefold())}
        names |= {v["item"] for v in self.rows["variant"].values() if v["company"] == company
                  and low in (v.get("caption") or "").casefold()}
        return names

    def channel_item_names(self, company, channel):
        return {v["item"] for v in self.rows["variant"].values() if v["company"] == company and v["channel"] == channel}

    def publication_refs(self, company, doctype):
        return {v["publication"] for v in self.rows["variant"].values()
                if v["company"] == company and v.get("publication_doctype") == doctype and v.get("publication")}

    @contextmanager
    def locked(self, key):
        with self.lock:
            yield

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class MemChecks:
    """``roles``: user -> {"company": str, "level": "writer"|"manager"}."""

    def __init__(self):
        self.users: dict[str, tuple[str, str]] = {}
        self.inactive: set[str] = set()
        self.unentitled: set[str] = set()

    def add(self, user: str, company: str, level: str = "writer") -> None:
        self.users[user] = (company, level)

    def company_active(self, company):
        return company not in self.inactive

    def entitled(self, company):
        return company not in self.unentitled

    def user_can(self, company, user, action):
        found = self.users.get(user)
        if not found or found[0] != company:
            return False
        return found[1] == "manager" or action != "approve"


class MemCatalog:
    def __init__(self):
        self.assets: dict[str, dict] = {}
        self.revisions: dict[tuple[str, int], dict] = {}

    def add(self, company: str, asset: str, revision: int = 1, kind: str = "image", approved: bool = True,
            filename: str = "banner.png") -> None:
        self.assets[asset] = {"name": asset, "company": company, "asset_type": kind, "mime_type": "image/png",
                              "filename": filename, "campaign": "", "current_revision": revision, "creation": 1.0}
        self.revisions[(asset, revision)] = {"company": company, "approved": approved, "mime_type": "image/png"}

    def asset(self, company, asset):
        row = self.assets.get(asset)
        return dict(row) if row and row["company"] == company else None

    def revision(self, company, asset, revision):
        row = self.revisions.get((asset, int(revision)))
        if not row or row["company"] != company or not self.asset(company, asset):
            return None
        return {"asset": asset, "revision": int(revision), "approved": row["approved"], "mime_type": row["mime_type"],
                "exists": True}

    def approved_assets(self, company, limit=500):
        return [{**a, "approved_revision": a["current_revision"]} for a in self.assets.values()
                if a["company"] == company and self.revisions[(a["name"], a["current_revision"])]["approved"]][:limit]


class MemAccounts:
    def __init__(self):
        self.rows: list[dict] = []

    def add(self, company: str, account: str, platform: str, label: str = "", enabled: bool = True,
            needs_reconnect: bool = False) -> None:
        self.rows.append({"company": company, "account": account, "platform": platform, "label": label or account,
                          "enabled": enabled, "needs_reconnect": needs_reconnect})

    def accounts(self, company):
        return [{k: r[k] for k in ("account", "label", "platform", "needs_reconnect")}
                for r in self.rows if r["company"] == company and r["enabled"]]

    def ok(self, company, channel, account):
        from reckon_sales_agent.content_studio.channel_rules import RULES

        want = RULES[channel].account_platform
        return any(r["company"] == company and r["account"] == account and r["platform"] == want and r["enabled"] for r in self.rows)


class MemTextPosts:
    def __init__(self):
        self.posts: dict[str, dict] = {}

    def schedule(self, company, user, item, variant, text, when):
        name = f"post-{next(_IDS)}"
        self.posts[name] = {"company": company, "item": item, "text": text, "when": when, "status": "scheduled" if when else "publishing",
                            "error": "", "external_id": "", "external_url": "", "account": variant.get("account")}
        return name

    def reschedule(self, company, post, when):
        self._own(company, post)["when"] = when

    def cancel(self, company, post):
        self._own(company, post)["status"] = "cancelled"

    def state(self, company, post):
        return dict(self._own(company, post))

    def _own(self, company, post):
        row = self.posts.get(post)
        if not row or row["company"] != company:
            raise KeyError(post)
        return row


class MemTasks:
    def __init__(self):
        self.tasks: dict[str, dict] = {}

    def create(self, company, user, item, title, channel_label, text, due):
        name = f"task-{next(_IDS)}"
        self.tasks[name] = {"company": company, "item": item, "title": title, "channel": channel_label, "text": text,
                            "due": due, "open": True}
        return name

    def move(self, company, task, due):
        self.tasks[task]["due"] = due

    def close(self, company, task):
        self.tasks[task]["open"] = False


class MemAudit:
    def __init__(self):
        self.rows: list[tuple[str, str, str, str, str]] = []

    def record(self, company, user, action, item, summary):
        self.rows.append((company, user, action, item, summary))


class MemMediaRequests:
    def __init__(self):
        self.available = True
        self.jobs: list[tuple[str, str, str]] = []
        self.outcome: dict = {"status": "generating"}

    def estimate(self, company, user, kind, brief, campaign):
        return {"available": self.available, "estimated_cost": 0.04 if self.available else 0.0, "currency": "USD",
                "reason": "" if self.available else "No picture service is set up."}

    def create(self, company, user, kind, brief, campaign):
        self.jobs.append((company, kind, brief))
        return f"JOB-{len(self.jobs)}"

    def status(self, company, user, job_id):
        return {"job": dict(self.outcome), "slides": list(self.outcome.get("slides") or []),
                "approvals": dict(self.outcome.get("approvals") or {})}


class MemLegacy:
    def __init__(self):
        self.posts: list[dict] = []

    def between(self, company, start, end):
        return [p for p in self.posts if p["company"] == company and start <= (p.get("scheduled_at") or 0) < end]


def build_deps(clock: Callable[[], float] = time.time, media_publisher=None) -> Deps:
    return Deps(repo=MemContentRepo(clock), checks=MemChecks(), catalog=MemCatalog(), accounts=MemAccounts(),
                media_publisher=media_publisher, text_posts=MemTextPosts(), tasks=MemTasks(), audit=MemAudit(),
                media_requests=MemMediaRequests(), legacy=MemLegacy())


def new_service(clock: Callable[[], float] = time.time, media_publisher=None) -> ContentService:
    return ContentService(build_deps(clock, media_publisher), clock)


# --------------------------------------------------------------------------- fake AI and channel ports (for SC3 / SC4)

class FakeIdeaGenerator:
    def __init__(self):
        self.requests: list[IdeaRequest] = []

    def generate(self, request: IdeaRequest) -> list[Idea]:
        self.requests.append(request)
        return [Idea(title=f"Idea {i + 1}: {request.brief[:40]}", angle="A simple angle", suggested_channels=("facebook",))
                for i in range(request.count)]


class FakeVariantWriter:
    def __init__(self):
        self.requests: list[VariantRequest] = []

    def write(self, request: VariantRequest) -> list[VariantDraft]:
        self.requests.append(request)
        return [VariantDraft(channel=c, caption=f"[{c}] {request.brief or request.base_text}"[:300], hashtags=("#fake",))
                for c in request.channels]


class FakeToneChecker:
    def __init__(self, findings: Sequence[ToneFinding] = ()):
        self.findings = tuple(findings)

    def check(self, request: ToneRequest) -> ToneResult:
        return ToneResult(self.findings)


class FakeChannelInsights(ChannelInsights):
    def __init__(self, supported: Sequence[str] = ("facebook",)):
        self.supported = set(supported)
        self.metrics: dict[str, MetricRow] = {}
        self.comments: dict[str, list[CommentRow]] = {}

    def supports(self, channel):
        return channel in self.supported

    def fetch_metrics(self, company, account, external_ids):
        return [self.metrics[i] for i in external_ids if i in self.metrics]

    def fetch_comments(self, company, account, external_id):
        return list(self.comments.get(external_id, []))
