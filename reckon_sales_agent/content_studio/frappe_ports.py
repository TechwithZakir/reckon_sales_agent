"""Frappe implementations of the content ports. Imports Frappe: not loaded by the pure unit tests.

All database access happens on the calling thread (the request or the RQ worker that owns the connection). Every read
filters by Company and system writes use ``ignore_permissions`` only after the service resolved the Company and checked
the person's role. No token, key or file passes through here: variants hold Media Asset names and versions only.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import frappe

from reckon_sales_agent.content_studio import calendar as cal
from reckon_sales_agent.content_studio import channel_rules as cr
from reckon_sales_agent.content_studio import workflow as wf
from reckon_sales_agent.content_studio.items import ContentService
from reckon_sales_agent.content_studio.library import MediaRepoCatalog
from reckon_sales_agent.content_studio.ports import Deps, MetricRow
from reckon_sales_agent.contracts.errors import ValidationFailed

DOCTYPES = {"item": "Content Item", "variant": "Content Variant", "idea": "Content Idea", "template": "Content Template",
            "hashtags": "Content Hashtag Set"}
JSON_FIELDS = {"item": ("brand_check", "media_requests"), "variant": ("hashtags", "media", "checks"),
               "idea": ("suggested_channels",), "template": ("channels", "tags"), "hashtags": ("tags",)}
JSON_DEFAULT = {"brand_check": {}, "checks": {}}                       # every other JSON field is a list
UTC_FIELDS = {"item": ("planned_at", "approved_at"), "variant": ("scheduled_for",)}
SYSTEM_FIELDS = ("creation", "modified")
TEXT_FIELDS = {"item": ("title", "notes"), "idea": ("title", "angle", "theme"), "template": ("template_name", "body"),
               "hashtags": ("set_name",), "variant": ("caption",)}
INT_FIELDS = ("revision", "approved_revision", "ai_generated", "usage_count", "manual")
POST, ACCOUNT, ITEM, VARIANT = "Sales Social Post", "Sales Social Account", "Content Item", "Content Variant"


# --------------------------------------------------------------------------- time helpers

def _system_zone():
    from zoneinfo import ZoneInfo

    try:
        return ZoneInfo(frappe.utils.get_system_timezone())
    except Exception:  # noqa: BLE001
        return timezone.utc


def _utc_naive(epoch: float) -> datetime:
    return datetime.fromtimestamp(float(epoch), timezone.utc).replace(tzinfo=None)


def _system_naive(epoch: float) -> datetime:
    return datetime.fromtimestamp(float(epoch), _system_zone()).replace(tzinfo=None)


def _utc_epoch(value) -> float:
    return cal.to_epoch(value) if value else 0.0


def _system_epoch(value) -> float:
    if not value:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    parsed = frappe.utils.get_datetime(value)
    return parsed.replace(tzinfo=_system_zone()).timestamp() if parsed.tzinfo is None else parsed.timestamp()


def _loads(value, default):
    if value in (None, ""):
        return json.loads(json.dumps(default))
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return json.loads(json.dumps(default))
    return value


def _default(field: str):
    return JSON_DEFAULT.get(field, [])


# --------------------------------------------------------------------------- repository

class FrappeContentRepo:
    def _row(self, kind: str, data) -> dict:
        row = dict(data)
        for field in JSON_FIELDS.get(kind, ()):
            row[field] = _loads(row.get(field), _default(field))
        for field in UTC_FIELDS.get(kind, ()):
            row[field] = _utc_epoch(row.get(field))
        for field in SYSTEM_FIELDS:
            row[field] = _system_epoch(row.get(field))
        for field in INT_FIELDS:
            if field in row:
                row[field] = int(row.get(field) or 0)
        if kind == "item":
            row["created_by"] = row.get("owner") or ""
        return row

    def _values(self, kind: str, fields: dict) -> dict:
        out = {}
        for key, value in fields.items():
            if key in ("created_by", "name", "creation", "modified"):
                continue
            if key in JSON_FIELDS.get(kind, ()):
                out[key] = json.dumps(value, ensure_ascii=False)
            elif key in UTC_FIELDS.get(kind, ()):
                out[key] = _utc_naive(value) if value else None
            else:
                out[key] = value
        return out

    def create(self, kind, fields):
        doc = frappe.get_doc({"doctype": DOCTYPES[kind], **self._values(kind, fields)})
        doc.insert(ignore_permissions=True)
        return doc.name

    def get(self, kind, name):
        if not name or not frappe.db.exists(DOCTYPES[kind], name):
            return None
        return self._row(kind, frappe.db.get_value(DOCTYPES[kind], name, "*", as_dict=True))

    def update(self, kind, name, /, **fields):
        doc = frappe.get_doc(DOCTYPES[kind], name)
        doc.update(self._values(kind, fields))
        doc.flags.ignore_permissions = True
        doc.save()

    def delete(self, kind, name):
        frappe.delete_doc(DOCTYPES[kind], name, ignore_permissions=True, force=True)

    def _filters(self, kind: str, company: str, filters: dict | None) -> dict | None:
        out: dict = {"company": company}
        for key, value in (filters or {}).items():
            if isinstance(value, tuple):
                op, ref = value
                if op == "in":
                    if not ref:
                        return None                                # an empty "in" list matches nothing
                    out[key] = ["in", list(ref)]
                elif key in SYSTEM_FIELDS:
                    out[key] = [op, _system_naive(ref)]
                elif key in UTC_FIELDS.get(kind, ()):
                    out[key] = [op, _utc_naive(ref)]
                else:
                    out[key] = [op, ref]
            else:
                out[key] = value
        return out

    def find(self, kind, company, filters=None, q="", offset=0, limit=25, order="modified desc"):
        doctype = DOCTYPES[kind]
        flt = self._filters(kind, company, filters)
        if flt is None:
            return [], 0
        or_filters = [[f, "like", f"%{q}%"] for f in TEXT_FIELDS[kind]] if q else None
        rows = frappe.get_all(doctype, filters=flt, or_filters=or_filters, fields=["*"], order_by=order,
                              limit_start=int(offset), limit_page_length=int(limit))
        total = len(frappe.get_all(doctype, filters=flt, or_filters=or_filters, pluck="name", limit_page_length=0)) \
            if or_filters else frappe.db.count(doctype, flt)
        return [self._row(kind, r) for r in rows], total

    def variants_of(self, item):
        return [self._row("variant", r) for r in frappe.get_all(VARIANT, filters={"item": item}, fields=["*"],
                                                                order_by="creation asc", limit_page_length=0)]

    def calendar_rows(self, company, start, end):
        window = ["between", [_utc_naive(start), _utc_naive(end)]]
        names = set(frappe.get_all(VARIANT, filters={"company": company, "scheduled_for": window}, pluck="item",
                                   limit_page_length=0))
        names |= set(frappe.get_all(ITEM, filters={"company": company, "planned_at": window}, pluck="name",
                                    limit_page_length=0))
        if not names:
            return []
        rows = frappe.get_all(ITEM, filters={"company": company, "name": ["in", sorted(names)],
                                             "status": ["!=", "Cancelled"]}, fields=["*"], limit_page_length=0)
        return [(self._row("item", r), self.variants_of(r["name"])) for r in rows]

    def items_with_status(self, statuses, limit=200):
        return [self._row("item", r) for r in frappe.get_all(ITEM, filters={"status": ["in", list(statuses)]}, fields=["*"],
                                                             limit_page_length=int(limit))]

    def search_item_names(self, company, q):
        found = set(frappe.get_all(ITEM, filters={"company": company}, or_filters=[["title", "like", f"%{q}%"],
                                                                                   ["notes", "like", f"%{q}%"]],
                                   pluck="name", limit_page_length=0))
        found |= set(frappe.get_all(VARIANT, filters={"company": company, "caption": ["like", f"%{q}%"]}, pluck="item",
                                    limit_page_length=0))
        return found

    def channel_item_names(self, company, channel):
        return set(frappe.get_all(VARIANT, filters={"company": company, "channel": channel}, pluck="item",
                                  limit_page_length=0))

    def publication_refs(self, company, doctype):
        return {n for n in frappe.get_all(VARIANT, filters={"company": company, "publication_doctype": doctype,
                                                            "publication": ["is", "set"]}, pluck="publication",
                                          limit_page_length=0) if n}

    @contextmanager
    def locked(self, key):
        with frappe.cache().lock(f"rsa-content:{key}", timeout=30):
            yield

    def commit(self):
        frappe.db.commit()

    def rollback(self):
        frappe.db.rollback()


# --------------------------------------------------------------------------- accounts, tasks, audit, legacy, media

class FrappeAccounts:
    def accounts(self, company):
        rows = frappe.get_all(ACCOUNT, filters={"company": company, "enabled": 1},
                              fields=["name", "account_name", "platform", "last_error", "token_expires_on"],
                              order_by="account_name asc", limit_page_length=100)
        today = frappe.utils.nowdate()  # "YYYY-MM-DD": plain text compares in date order
        # Same rule as the Integrations page: a recorded error, or a token past its end date, means "reconnect".
        return [{"account": r.name, "label": r.account_name or r.name, "platform": r.platform,
                 "needs_reconnect": bool(r.last_error) or bool(r.token_expires_on and str(r.token_expires_on) < today)}
                for r in rows]

    def ok(self, company, channel, account):
        row = frappe.db.get_value(ACCOUNT, account, ["company", "platform", "enabled"], as_dict=True) if account else None
        return bool(row and row.company == company and row.enabled and row.platform == cr.RULES[channel].account_platform)


class FrappeTasks:
    """A "post by hand" task for the person who is approving: a ToDo with the text ready to copy."""

    def create(self, company, user, item, title, channel_label, text, due):
        doc = frappe.get_doc({
            "doctype": "ToDo", "allocated_to": user, "reference_type": ITEM, "reference_name": item, "priority": "Medium",
            "date": _system_naive(due).date() if due else frappe.utils.nowdate(),
            "description": frappe.utils.escape_html(f"Post by hand on {channel_label}: {title}") + "<br><br>"
                           + frappe.utils.escape_html(text).replace("\n", "<br>")})
        doc.insert(ignore_permissions=True)
        return doc.name

    def _own(self, company, task):
        row = frappe.db.get_value("ToDo", task, ["reference_type", "reference_name"], as_dict=True)
        if not row or row.reference_type != ITEM or frappe.db.get_value(ITEM, row.reference_name, "company") != company:
            raise ValidationFailed("That task cannot be found.", f"task {task} not in {company}")

    def move(self, company, task, due):
        self._own(company, task)
        frappe.db.set_value("ToDo", task, "date", _system_naive(due).date())

    def close(self, company, task):
        self._own(company, task)
        frappe.db.set_value("ToDo", task, "status", "Closed")


class FrappeAudit:
    def record(self, company, user, action, item, summary):
        from reckon_sales_agent.usage import log_activity

        # The reference must be a record that exists: ideas and templates are not Content Items, and a deleted entry is
        # named in the summary instead.
        doctype = {"ideas_saved": DOCTYPES["idea"], "template_saved": DOCTYPES["template"]}.get(action, ITEM)
        if action == "library_deleted":
            ref, summary = None, f"{summary} {item}"
        else:
            ref = SimpleNamespace(doctype=doctype, name=item)
        log_activity(company, f"content_{action}", ref, summary, agent="Social",
                     policy_outcome="approved by a person" if action in ("approved", "scheduled", "published_now") else None)


class FrappeLegacyPosts:
    """Old Sales Social Posts for the calendar. Posts made by this module for text-only variants are left out."""

    def between(self, company, start, end):
        ours = FrappeContentRepo().publication_refs(company, POST)
        rows = frappe.get_all(POST, filters={"company": company, "scheduled_at": ["between", [_system_naive(start), _system_naive(end)]]},
                              fields=["name", "title", "status", "scheduled_at", "campaign", "content"], limit_page_length=500)
        out = []
        for r in rows:
            if r["name"] in ours:
                continue
            targets = frappe.get_all("Sales Social Post Target", filters={"parent": r["name"]},
                                     fields=["platform", "social_account"], limit_page_length=20)
            labels = {t["social_account"]: frappe.db.get_value(ACCOUNT, t["social_account"], "account_name") or ""
                      for t in targets if t["social_account"]}
            out.append({"name": r["name"], "title": r["title"], "status": r["status"], "campaign": r.get("campaign") or "",
                        "scheduled_at": _system_epoch(r["scheduled_at"]), "content": r.get("content") or "",
                        "targets": [{"platform": t["platform"], "account_label": labels.get(t["social_account"], "")}
                                    for t in targets]})
        return out


class FrappeMediaRequests:
    """Asks Media Studio to make a picture. The cost is shown first; nothing is made without a confirm."""

    def _service(self):
        from reckon_sales_agent.media.service import build_media_service

        return build_media_service()

    def _request(self, kind, brief, campaign):
        from reckon_sales_agent.contracts.media import MediaGenerationRequest

        return MediaGenerationRequest(brief=brief, asset_type=kind, campaign=campaign or None)

    def estimate(self, company, user, kind, brief, campaign):
        service = self._service()
        method = getattr(service, "estimate_cost", None)
        if method is None:
            return {"available": False, "estimated_cost": 0.0, "currency": "USD", "reason": "Cost estimates are not available yet."}
        out = method(company, user, self._request(kind, brief, campaign))
        return {"available": bool(out.get("available")), "estimated_cost": float(out.get("estimated_cost") or 0),
                "currency": out.get("currency") or "USD", "reason": str(out.get("reason") or "")}

    def create(self, company, user, kind, brief, campaign):
        service = self._service()
        request = self._request(kind, brief, campaign)
        ref = service.create_carousel(company, user, request, 4) if kind == "carousel" \
            else service.create_generation(company, user, request)
        return ref.job_id

    def status(self, company, user, job_id):
        service = self._service()
        job = service.get_job(company, user, job_id)
        slides = []
        for one in job.get("slides") or []:
            if one.get("job_id"):
                slides.append(service.get_job(company, user, one["job_id"]))
        approvals = {}
        for one in slides or [job]:
            if one.get("asset"):
                try:
                    approvals[one["asset"]] = service.get_asset(company, user, one["asset"]).approval_status
                except Exception:  # noqa: BLE001 - the picture shows as not approved; the page stays usable
                    approvals[one["asset"]] = ""
        return {"job": job, "slides": slides, "approvals": approvals}


# --------------------------------------------------------------------------- text-only posts (existing social post path)

class FrappeTextPosts:
    """Text-only posts use ``agents/social_agent`` (SC4 keeps ``publish(post)`` and ``publish_due_posts()`` stable)."""

    def _doc(self, company, post):
        doc = frappe.get_doc(POST, post) if post and frappe.db.exists(POST, post) else None
        if not doc or doc.company != company:
            raise ValidationFailed("That post cannot be found.", f"post {post} not in {company}")
        return doc

    def schedule(self, company, user, item, variant, text, when):
        from reckon_sales_agent.agents import social_agent
        from reckon_sales_agent.agents.social import compose

        item_row = frappe.db.get_value(ITEM, item, ["title", "language", "campaign"], as_dict=True)
        account = frappe.db.get_value(ACCOUNT, variant["account"], ["platform"], as_dict=True)
        doc = frappe.get_doc({
            "doctype": POST, "company": company, "title": item_row.title, "language": item_row.language or "English",
            "campaign": item_row.campaign or None, "content": variant["caption"], "hashtags": " ".join(variant.get("hashtags") or []),
            "link_url": variant.get("link") or "", "alt_text": variant.get("alt_text") or "",
            "scheduled_at": _system_naive(when) if when else None,
            "targets": [{"social_account": variant["account"], "platform": account.platform if account else ""}]})
        if compose(doc.content, doc.hashtags) != text:                 # the sent text must be exactly what was approved
            raise ValidationFailed("The post text could not be prepared. Please try again.", "text mismatch")
        doc.insert(ignore_permissions=True)
        social_agent.submit(doc)
        doc.reload()
        social_agent.approve(doc, acknowledge_issues=True)
        if not when:
            frappe.enqueue("reckon_sales_agent.content_studio.frappe_ports.run_text_post", queue="default", timeout=600,
                           enqueue_after_commit=True, job_id=f"rsa-text-post-{doc.name}", deduplicate=True, post=doc.name)
        return doc.name

    def reschedule(self, company, post, when):
        from reckon_sales_agent.agents.approvals import fingerprint
        from reckon_sales_agent.agents.social import post_payload

        doc = self._doc(company, post)
        if doc.status not in ("Scheduled", "Approved"):
            raise ValidationFailed("This post can no longer be moved.", f"post status {doc.status}")
        doc.db_set("scheduled_at", _system_naive(when))
        doc.reload()
        doc.db_set({"status": "Scheduled", "approval_fingerprint": fingerprint(post_payload(doc))})

    def cancel(self, company, post):
        doc = self._doc(company, post)
        if doc.status in ("Published", "Partly Published"):
            raise ValidationFailed("This post is already published.", f"post status {doc.status}")
        doc.db_set("status", "Cancelled")

    def state(self, company, post):
        doc = self._doc(company, post)
        status = {"Published": "published", "Partly Published": "published", "Failed": "failed", "Cancelled": "cancelled",
                  "Approved": "publishing"}.get(doc.status, "scheduled")
        target = doc.targets[0] if doc.targets else None
        return {"status": status, "error": ((target.error if target else "") or "")[:300] if status == "failed" else "",
                "external_id": (target.external_post_id if target else "") or "",
                "external_url": (target.post_url if target else "") or ""}


def run_text_post(post: str) -> None:
    """RQ job: publish an approved text-only post now, after checking the content item's approval is still current."""
    from reckon_sales_agent.agents import social_agent

    if not post or not frappe.db.exists(POST, post):
        return
    doc = frappe.get_doc(POST, post)
    if doc.status not in ("Approved", "Scheduled"):
        return
    repo = FrappeContentRepo()
    variant = next(iter(frappe.get_all(VARIANT, filters={"company": doc.company, "publication_doctype": POST, "publication": post},
                                       pluck="name", limit_page_length=1)), None)
    row = repo.get("variant", variant) if variant else None
    item = repo.get("item", row["item"]) if row else None
    if not item or item["company"] != doc.company or not wf.approval_current(item, repo.variants_of(item["name"])):
        doc.db_set("status", "Cancelled")                          # the content changed after approval: never send it
        frappe.db.commit()
        return
    try:
        social_agent.publish(doc)
        frappe.db.commit()
    except Exception as exc:  # noqa: BLE001 - detail may hold a URL or token: only the title is logged
        from reckon_sales_agent.content_studio.publishing_bridge import plain_failure

        frappe.db.rollback()
        frappe.db.set_value(POST, post, "status", "Failed")
        for target in doc.targets[:1]:                              # the reason the post screen shows, in plain words
            if not (frappe.db.get_value("Sales Social Post Target", target.name, "error") or ""):
                frappe.db.set_value("Sales Social Post Target", target.name, "error", plain_failure(exc))
        frappe.log_error(title="Social Content text post failed", reference_doctype=POST, reference_name=post)
        frappe.db.commit()


# --------------------------------------------------------------------------- metrics (SC3 owns the DocType)

class FrappeMetricsReader:
    """Reads ``Content Metric`` rows (a DocType SC3 adds). Returns nothing while the DocType does not exist."""

    def read(self, company, start, end, channel=""):
        if not frappe.db.exists("DocType", "Content Metric"):
            return []
        filters = {"company": company, "captured_at": ["between", [_utc_naive(start), _utc_naive(end)]]}
        if channel:
            filters["channel"] = channel
        fields = ["variant", "channel", "captured_at", "impressions", "reach", "likes", "comments", "shares", "clicks", "saves",
                  "video_views", "source"]
        meta = frappe.get_meta("Content Metric")
        fields = [f for f in fields if meta.has_field(f)]
        return [MetricRow(**{**{k: (r.get(k) or 0) for k in fields if k not in ("variant", "channel", "source", "captured_at")},
                             "variant": r.get("variant") or "", "channel": r.get("channel") or "",
                             "captured_at": _utc_epoch(r.get("captured_at")), "source": r.get("source") or "api"})
                for r in frappe.get_all("Content Metric", filters=filters, fields=fields, limit_page_length=5000)]


# --------------------------------------------------------------------------- wiring

def build() -> ContentService:
    from reckon_sales_agent.media.frappe_ports import FrappeMediaChecks, FrappeMediaRepo
    from reckon_sales_agent.media.publishing.frappe_ports import build as build_publishing

    deps = Deps(repo=FrappeContentRepo(), checks=FrappeMediaChecks(), catalog=MediaRepoCatalog(FrappeMediaRepo()),
                accounts=FrappeAccounts(), media_publisher=build_publishing(), text_posts=FrappeTextPosts(),
                tasks=FrappeTasks(), audit=FrappeAudit(), media_requests=FrappeMediaRequests(), legacy=FrappeLegacyPosts(),
                timezone=lambda company: frappe.conf.get("rsa_content_timezone") or cal.DEFAULT_TZ)
    return ContentService(deps)
