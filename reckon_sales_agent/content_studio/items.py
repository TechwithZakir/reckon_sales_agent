"""Content Items: create, edit, approve the exact revision, schedule, publish, cancel, duplicate. Pure: ports only.

Every method takes the Company and user the server resolved (never from the browser), checks the Company, the
subscription and the person's role, loads rows filtered by that Company (another Company's name looks missing) and
re-checks the approval fingerprint before anything is scheduled or published. Rows are plain dicts; see ``ports``.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Sequence

from reckon_sales_agent.content_studio import calendar as cal
from reckon_sales_agent.content_studio import channel_rules as cr
from reckon_sales_agent.content_studio import media_progress
from reckon_sales_agent.content_studio import workflow as wf
from reckon_sales_agent.content_studio.ports import Deps, VariantDraft
from reckon_sales_agent.content_studio.publishing_bridge import PublishBridge, variant_text
from reckon_sales_agent.content_studio.workflow import ContentError, denied, not_found
from reckon_sales_agent.contracts.errors import (
    BudgetExceeded,
    PermissionDenied,
    ProviderRejected,
    ProviderUnavailable,
)

MAX_TITLE, MAX_NOTES, MAX_VARIANTS = 140, 2000, len(cr.CHANNELS)
_URL = re.compile(r"^https?://[^\s<>\"']{4,490}$", re.I)
_NAME = re.compile(r"^(?!.*\.\.)[\w\-. :]{1,140}$")
SEARCHABLE_STATUSES = frozenset(wf.ITEM_STATUSES)


def _clip(value, limit: int) -> str:
    return str(value or "").strip()[:limit]


def parse_json(value, default):
    """Arguments that are lists or objects arrive as JSON text from the browser."""
    if value is None or value == "":
        return default
    if isinstance(value, (list, dict, tuple)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        raise ContentError("Something in the form could not be read. Please try again.", "content_template_invalid",
                           "bad json") from None


def drafts_to_inputs(drafts: Sequence[VariantDraft]) -> list[dict]:
    return [{"channel": d.channel, "caption": d.caption, "hashtags": list(d.hashtags), "link": d.link,
             "alt_text": d.alt_text, "title": d.title, "summary": d.summary} for d in drafts]


class ContentService:
    def __init__(self, deps: Deps, clock: Callable[[], float] = time.time):
        self.d, self.clock = deps, clock
        self.bridge = PublishBridge(deps)

    # ------------------------------------------------------------------ small helpers
    @property
    def repo(self):
        return self.d.repo

    def tz(self, company: str) -> str:
        return (self.d.timezone(company) if callable(self.d.timezone) else None) or cal.DEFAULT_TZ

    def _is_manager(self, company: str, user: str) -> bool:
        return bool(self.d.checks.user_can(company, user, "approve"))

    def _row(self, company: str, name: str) -> dict:
        row = self.repo.get("item", name) if name and _NAME.match(str(name)) else None
        if not row or row["company"] != company:                  # same answer for missing and someone else's
            raise not_found(detail=f"{name} not in {company}")
        return row

    def _load(self, company: str, name: str) -> tuple[dict, list[dict]]:
        row = self._row(company, name)
        return row, self._variants(company, row)

    def _variants(self, company: str, row: dict) -> list[dict]:
        return [v for v in self.repo.variants_of(row["name"]) if v["company"] == company]

    def _audit(self, company: str, user: str, action: str, item: str, summary: str = "") -> None:
        self.d.audit.record(company, user, action, item, summary[:200])

    def _commit(self) -> None:
        self.repo.commit()

    # ------------------------------------------------------------------ views
    def _labels(self, company: str) -> dict[str, str]:
        return {a["account"]: a["label"] for a in self.d.accounts.accounts(company)}

    def variant_view(self, company: str, v: dict, labels: dict[str, str] | None = None) -> dict:
        labels = labels if labels is not None else self._labels(company)
        r = cr.rule(v["channel"])
        media = []
        for m in v.get("media") or []:
            rev = self.d.catalog.revision(company, m["asset"], int(m["revision"]))
            media.append({"asset": m["asset"], "revision": int(m["revision"]), "kind": m.get("kind") or "image",
                          "filename": m.get("filename") or "", "approved": bool(rev and rev.get("approved"))})
        issues = [i.as_dict() for i in cr.check_variant(
            v["channel"], caption=v.get("caption", ""), hashtags=v.get("hashtags") or [], link=v.get("link", ""),
            title=v.get("title", ""), summary=v.get("summary", ""), media_kinds=[m["kind"] for m in media])]
        return {"channel": v["channel"], "channel_label": r.label, "publish_mode": r.publish_mode,
                "account": v.get("account") or "", "account_label": labels.get(v.get("account") or "", ""),
                "title": v.get("title") or "", "summary": v.get("summary") or "", "caption": v.get("caption") or "",
                "hashtags": list(v.get("hashtags") or []), "link": v.get("link") or "", "alt_text": v.get("alt_text") or "",
                "media": media, "composed_text": variant_text(v), "status": v["status"],
                "scheduled_for": cal.iso(v.get("scheduled_for")), "publication": v.get("publication") or "",
                "publication_doctype": v.get("publication_doctype") or "", "external_id": v.get("external_id") or "",
                "external_url": v.get("external_url") or "", "last_error": v.get("last_error") or "",
                "manual": bool(v.get("manual")), "issues": issues, "variant": v.get("name") or ""}

    def item_view(self, company: str, user: str, row: dict, variants: list[dict]) -> dict:
        is_manager = self._is_manager(company, user)
        labels = self._labels(company)
        return {
            "name": row["name"], "title": row["title"], "status": row["status"], "revision": int(row["revision"]),
            "approved_revision": int(row.get("approved_revision") or 0), "approved_by": row.get("approved_by") or "",
            "approved_at": cal.iso(row.get("approved_at")), "approval_comment": row.get("approval_comment") or "",
            "approval_current": wf.approval_current(row, variants), "ai_generated": bool(row.get("ai_generated")),
            "human_reviewed": bool(row.get("human_reviewed_by")), "language": row.get("language") or "English",
            "objective": row.get("objective") or "", "campaign": row.get("campaign") or "", "idea": row.get("idea") or "",
            "template": row.get("template") or "", "notes": row.get("notes") or "", "planned_at": cal.iso(row.get("planned_at")),
            "created_by": row.get("created_by") or "", "modified": cal.iso(row.get("modified")),
            "brand_check": row.get("brand_check") or {},
            "variants": [self.variant_view(company, v, labels) for v in sorted(variants, key=lambda x: cr.CHANNELS.index(x["channel"]))],
            "actions": wf.actions_for(row, variants, is_manager=is_manager, is_owner=row.get("created_by") == user),
            "media_requests": [{**m, "requested_at": cal.iso(m.get("requested_at")), "closed_at": cal.iso(m.get("closed_at"))}
                               for m in row.get("media_requests") or []],
            "pending_media_requests": self._pending_media(row)}

    def _pending_media(self, row: dict) -> list[dict]:
        """Picture requests still open (not used, dismissed or retried) from the last two days, newest first. The page asks
        ``get_media_request`` for each one after a reload, so a picture that was being made is not lost."""
        cutoff = self.clock() - 2 * 86400
        open_ones = [m for m in row.get("media_requests") or [] if not m.get("closed_at") and (m.get("requested_at") or 0) >= cutoff]
        return [{"job_id": m["job_id"], "kind": m.get("kind") or "image", "requested_at": cal.iso(m.get("requested_at"))}
                for m in reversed(open_ones)][:5]

    def summary(self, row: dict, variants: list[dict]) -> dict:
        first = next((v for v in variants if (v.get("caption") or "").strip()), None)
        times = [v["scheduled_for"] for v in variants if v.get("scheduled_for")]
        return {"name": row["name"], "title": row["title"], "status": row["status"], "revision": int(row["revision"]),
                "channels": [v["channel"] for v in variants], "planned_at": cal.iso(row.get("planned_at")),
                "first_scheduled_for": cal.iso(min(times)) if times else None, "campaign": row.get("campaign") or "",
                "ai_generated": bool(row.get("ai_generated")), "modified": cal.iso(row.get("modified")),
                "media_count": sum(len(v.get("media") or []) for v in variants),
                "caption_preview": " ".join((first or {}).get("caption", "").split())[:140]}

    # ------------------------------------------------------------------ variants input
    def parse_variants(self, company: str, raw, *, strict_media: bool = True) -> list[dict]:
        """Normalise the variants a person sent. Drafts may be unfinished; hard problems are refused here, the rest is
        checked again when the post is submitted."""
        items = parse_json(raw, [])
        if not isinstance(items, list) or len(items) > MAX_VARIANTS:
            raise ContentError("Choose up to one version per channel.", "content_invalid_channel")
        accounts = {a["account"]: a for a in self.d.accounts.accounts(company)}
        seen: set[str] = set()
        out: list[dict] = []
        for entry in items:
            if not isinstance(entry, dict):
                raise ContentError("Something in the form could not be read. Please try again.", "content_template_invalid")
            r = cr.rule(str(entry.get("channel") or ""))
            if r.channel in seen:
                raise ContentError(f"There are two {r.label} versions. Keep one.", "content_invalid_channel")
            seen.add(r.channel)
            account = _clip(entry.get("account"), 140) if r.account_platform else ""
            if account and (account not in accounts or accounts[account].get("platform") != r.account_platform):
                raise ContentError(f"Choose one of your connected {r.label} accounts.", "content_account_invalid")
            link = _clip(entry.get("link"), 500)
            if link and not _URL.match(link):
                raise ContentError("Links must start with http:// or https://.", "content_template_invalid", "bad link")
            caption = str(entry.get("caption") or "").strip()
            if len(caption) > cr.HARD_TEXT_CAP:
                raise ContentError("This text is too long.", "content_caption_too_long")
            media = self._media(company, entry.get("media"), strict_media)
            out.append({"channel": r.channel, "account": account, "caption": caption,
                        "hashtags": cr.clean_hashtags(entry.get("hashtags")), "link": link,
                        "title": _clip(entry.get("title"), 300), "summary": _clip(entry.get("summary"), 600),
                        "alt_text": _clip(entry.get("alt_text"), 1000), "media": media})
        return out

    def _media(self, company: str, raw, strict: bool) -> list[dict]:
        items = parse_json(raw, [])
        if not isinstance(items, list) or len(items) > 10:
            raise ContentError("A post can have up to 10 pictures or videos.", "content_media_not_found")
        out: list[dict] = []
        for m in items:
            try:
                asset, revision = str(m["asset"]), int(m["revision"])
            except (KeyError, TypeError, ValueError):
                raise ContentError("Choose a picture from the library.", "content_media_not_found") from None
            if not _NAME.match(asset) or revision < 1 or any(x["asset"] == asset and x["revision"] == revision for x in out):
                raise ContentError("Choose a picture from the library.", "content_media_not_found")
            record, rev = self.d.catalog.asset(company, asset), self.d.catalog.revision(company, asset, revision)
            if not record or not rev:
                raise ContentError("That picture cannot be found.", "content_media_not_found", f"{asset} not in {company}")
            if strict and not rev.get("approved"):
                raise ContentError("This picture version is not approved. Approve it in Media Studio first.",
                                   "content_media_not_approved")
            out.append({"asset": asset, "revision": revision, "kind": record.get("asset_type") or "image",
                        "filename": record.get("filename") or ""})
        return out

    # ------------------------------------------------------------------ create and edit
    def create_item(self, company: str, user: str, title: str, language: str = "English", campaign: str = "",
                    idea: str = "", template: str = "", objective: str = "", notes: str = "", planned_at=None,
                    variants=None, ai_generated: bool = False) -> dict:
        wf.guard(self.d.checks, company, user, "create")
        title = _clip(title, MAX_TITLE)
        if not title:
            raise ContentError("Give the post a short title.", "content_template_invalid", "title empty")
        if language not in wf.LANGUAGES:
            raise ContentError("Choose English or Bangla.", "content_template_invalid", "language")
        idea_row = self._owned("idea", company, idea) if idea else None
        if template:
            self._owned("template", company, template)
        parsed = self.parse_variants(company, variants)
        row = {"company": company, "title": title, "status": "Draft", "revision": 1, "approved_revision": 0,
               "approved_by": "", "approved_at": 0, "approval_comment": "", "fingerprint": "", "language": language,
               "objective": _clip(objective, 300), "campaign": _clip(campaign, 140), "idea": idea or "",
               "template": template or "", "notes": _clip(notes, MAX_NOTES),
               "planned_at": cal.parse_time(planned_at, self.tz(company)) if planned_at else 0,
               "created_by": user, "ai_generated": 1 if ai_generated else 0,
               "human_reviewed_by": "" if ai_generated else user, "brand_check": {}, "media_requests": [],
               "content_hash": wf.content_hash(parsed)}
        name = self.repo.create("item", row)
        for v in parsed:
            self.repo.create("variant", {**self._variant_defaults(company, name, "Draft"), **v})
        if idea_row:
            self.repo.update("idea", idea, status="Used", item=name)
        self._audit(company, user, "created", name, title)
        self._commit()
        return self.get_item(company, user, name)

    @staticmethod
    def _variant_defaults(company: str, item: str, status: str) -> dict:
        return {"company": company, "item": item, "status": status, "scheduled_for": 0, "publication": "",
                "publication_doctype": "", "external_id": "", "external_url": "", "last_error": "", "manual": 0, "checks": {}}

    def _owned(self, kind: str, company: str, name: str) -> dict:
        row = self.repo.get(kind, name) if name and _NAME.match(str(name)) else None
        if not row or row["company"] != company:
            raise not_found("That record cannot be found.", f"{kind} {name} not in {company}")
        return row

    def _assert_editable(self, row: dict) -> None:
        if row["status"] == "Publishing":
            raise ContentError("This post is being sent right now. Try again in a minute.", "content_in_flight")
        if row["status"] in wf.FINAL:
            raise ContentError("This post is finished and can no longer be changed. Duplicate it to make a new one.",
                               "content_final")
        if row["status"] not in wf.EDITABLE:
            raise ContentError("This post can no longer be changed. Duplicate it to make a new one.", "content_not_editable")

    def update_item(self, company: str, user: str, item: str, title=None, language=None, campaign=None, objective=None,
                    notes=None, planned_at=None, variants=None, _ai_write: bool = False) -> dict:
        wf.guard(self.d.checks, company, user, "create")
        with self.repo.locked(f"content-item:{item}"):
            row, current = self._load(company, item)
            self._assert_editable(row)
            fields: dict = {}
            if title is not None:
                fields["title"] = _clip(title, MAX_TITLE)
                if not fields["title"]:
                    raise ContentError("Give the post a short title.", "content_template_invalid", "title empty")
            if language is not None:
                if language not in wf.LANGUAGES:
                    raise ContentError("Choose English or Bangla.", "content_template_invalid", "language")
                fields["language"] = language
            if campaign is not None:
                fields["campaign"] = _clip(campaign, 140)
            if objective is not None:
                fields["objective"] = _clip(objective, 300)
            if notes is not None:
                fields["notes"] = _clip(notes, MAX_NOTES)
            if planned_at is not None:
                if row["status"] == "Scheduled":
                    raise ContentError("Use reschedule to move a scheduled post.", "content_not_editable")
                fields["planned_at"] = cal.parse_time(planned_at, self.tz(company)) if planned_at != "" else 0
            if variants is not None:
                parsed = self.parse_variants(company, variants)
                changed = wf.content_hash(parsed) != wf.content_hash(current)
                if changed:
                    fields.update(self._content_changed(company, user, row, current, parsed, _ai_write))
            if fields:
                self.repo.update("item", item, **fields)
                self._audit(company, user, "edited", item, ", ".join(sorted(fields))[:150])
            self._commit()
        return self.get_item(company, user, item)

    def _content_changed(self, company: str, user: str, row: dict, current: list[dict], parsed: list[dict],
                         ai_write: bool) -> dict:
        """The approved content changed: stop what was queued, bump the revision, clear the approval, replace variants."""
        self._cancel_queued(company, user, row, current)
        pending = row["status"] == "Pending Approval"
        new_status = "Pending Approval" if pending else "Draft"
        planned = row.get("planned_at") or min((v["scheduled_for"] for v in current if v.get("scheduled_for")), default=0)
        existing = {v["channel"]: v for v in current}
        for channel in set(existing) - {p["channel"] for p in parsed}:
            self.repo.delete("variant", existing[channel]["name"])
        for p in parsed:
            fields = {**self._variant_defaults(company, row["name"], new_status), **p}
            if p["channel"] in existing:
                self.repo.update("variant", existing[p["channel"]]["name"], **{k: v for k, v in fields.items() if k != "item"})
            else:
                self.repo.create("variant", fields)
        out = {"revision": int(row["revision"]) + 1, "approved_revision": 0, "approved_by": "", "approved_at": 0,
               "approval_comment": "", "fingerprint": "", "status": new_status, "content_hash": wf.content_hash(parsed),
               "planned_at": planned}
        if ai_write:
            out["ai_generated"] = 1
            out["human_reviewed_by"] = ""
        else:
            out["human_reviewed_by"] = user
        return out

    def _cancel_queued(self, company: str, user: str, row: dict, variants: list[dict]) -> None:
        """Stop what is queued. Cancelling a picture post needs the approve right: a writer's edit uses the approver's."""
        actor = user if self._is_manager(company, user) else (row.get("approved_by") or user)
        try:
            self.bridge.cancel(company, actor, variants)
        except PermissionDenied:
            raise ContentError("Ask a manager to cancel the scheduled post before changing it.", "content_permission") from None

    def set_variants(self, company: str, user: str, item: str, drafts: Sequence[VariantDraft],
                     merge: bool = True) -> dict:
        """For the AI writer (SC3): write drafted variants into a Draft/Pending item. ``merge`` keeps the item's other
        channels. The item is marked AI written and has no human review yet."""
        row, current = self._load(company, item)
        if row["status"] not in ("Draft", "Pending Approval"):
            raise ContentError("Only a draft can be rewritten.", "content_not_editable")
        wf.guard(self.d.checks, company, user, "create")
        keep = {v["channel"]: v for v in current} if merge else {}
        for d in drafts_to_inputs(drafts):
            old = keep.get(d["channel"], {})
            keep[d["channel"]] = {**d, "link": d["link"] or old.get("link", ""), "media": old.get("media") or [],
                                  "account": old.get("account") or ""}
        return self.update_item(company, user, item, variants=list(keep.values()), _ai_write=True)

    def attach_media(self, company: str, user: str, item: str, asset: str, revision: int, channel: str = "") -> dict:
        wf.guard(self.d.checks, company, user, "create")
        row, current = self._load(company, item)
        if not current:
            raise ContentError("Add a channel to the post first, then add the picture.", "content_no_variants")
        if channel:
            cr.rule(channel)
        merged = []
        for v in current:
            media = [dict(m) for m in v.get("media") or []]
            if not channel or v["channel"] == channel:
                if cr.rule(v["channel"]).max_media <= 1:
                    media = []
                media.append({"asset": asset, "revision": int(revision)})
            merged.append({**v, "media": media})
        if channel and channel not in {v["channel"] for v in current}:
            raise ContentError("That channel is not part of this post.", "content_invalid_channel")
        return self.update_item(company, user, item, variants=merged)

    def request_media(self, company: str, user: str, item: str, kind: str, confirm: bool = False) -> dict:
        wf.guard(self.d.checks, company, user, "create")
        with self.repo.locked(f"content-item:{item}"):
            row, current = self._load(company, item)
            self._assert_editable(row)
            if kind not in cr.MEDIA_KINDS:
                raise ContentError("Choose picture, carousel or video.", "content_template_invalid", "kind")
            if kind == "video":
                return {"needs_confirm": False, "estimate": {"available": False, "estimated_cost": 0.0, "currency": "USD",
                                                             "reason": "Videos are made in Video Studio."},
                        "open_page": "video-studio"}
            first = next((v.get("caption") for v in current if (v.get("caption") or "").strip()), "")
            brief = f"{row['title']}. {first}".strip()[:1000]
            if len(brief) < 3:
                raise ContentError("Write a few words about the post first.", "content_template_invalid", "brief")
            estimate = self.d.media_requests.estimate(company, user, kind, brief, row.get("campaign") or "")
            if not confirm:
                return {"needs_confirm": True, "estimate": estimate}
            if not estimate.get("available", True):
                raise ContentError(estimate.get("reason") or "Making pictures is not available right now.",
                                   "content_confirm_needed")
            try:
                job = self.d.media_requests.create(company, user, kind, brief, row.get("campaign") or "")
            except BudgetExceeded as exc:
                raise ContentError("The picture budget for this month is used up. Ask an administrator to raise it.",
                                   "content_budget") from exc
            except (ProviderUnavailable, ProviderRejected) as exc:
                raise ContentError("The picture service could not start this. Try again in a few minutes.",
                                   "content_media_failed") from exc
            requests = list(row.get("media_requests") or []) + [{"job_id": job, "kind": kind, "requested_at": self.clock()}]
            self.repo.update("item", item, media_requests=requests[-20:])
            self._audit(company, user, "media_requested", item, kind)
            self._commit()
        return {"needs_confirm": False, "estimate": estimate, "job_id": job}

    def retry_media_request(self, company: str, user: str, item: str, job_id: str, confirm: bool = False) -> dict:
        """Ask again for a picture that did not work. It is a new request (a new cost), so the person confirms again."""
        wf.guard(self.d.checks, company, user, "create")
        row, _ = self._load(company, item)
        mine = {m.get("job_id"): m for m in row.get("media_requests") or []}
        if job_id not in mine:
            raise not_found()
        current = self.get_media_request(company, user, item, job_id)
        if current["state"] != "failed":
            raise ContentError("That picture did not fail, so there is nothing to retry.", "content_not_editable")
        out = self.request_media(company, user, item, mine[job_id].get("kind") or "image", confirm)
        if out.get("job_id"):
            with self.repo.locked(f"content-item:{item}"):
                fresh, _ = self._load(company, item)
                marked = [{**m, "retried_as": out["job_id"], "closed_at": self.clock()} if m.get("job_id") == job_id else m
                          for m in fresh.get("media_requests") or []]
                self.repo.update("item", item, media_requests=marked)
                self._commit()
        return out

    def close_media_request(self, company: str, user: str, item: str, job_id: str) -> dict:
        """The person used or dismissed this picture request, so it no longer comes back after a reload."""
        wf.guard(self.d.checks, company, user, "create")
        with self.repo.locked(f"content-item:{item}"):
            row, _ = self._load(company, item)
            found = False
            marked = []
            for m in row.get("media_requests") or []:
                if m.get("job_id") == job_id:
                    found = True
                    m = {**m, "closed_at": m.get("closed_at") or self.clock()}
                marked.append(m)
            if not found:
                raise not_found()
            self.repo.update("item", item, media_requests=marked)
            self._commit()
        return {"ok": True}

    def get_media_request(self, company: str, user: str, item: str, job_id: str) -> dict:
        """How a picture asked for from this post is doing. Only requests made from this post can be looked up."""
        wf.guard(self.d.checks, company, user, "view")
        row, _ = self._load(company, item)
        mine = {m.get("job_id"): m for m in row.get("media_requests") or []}
        if job_id not in mine:
            raise not_found()
        found = self.d.media_requests.status(company, user, job_id)
        return media_progress.view(job_id, mine[job_id].get("kind") or "image", found.get("job") or {}, found.get("slides") or None,
                                   found.get("approvals") or {})

    # ------------------------------------------------------------------ approval
    def _blocking(self, variants: list[dict]) -> str | None:
        for v in variants:
            rule = cr.rule(v["channel"])
            if rule.account_platform and not (v.get("account") or ""):
                return f"{rule.label}: choose where to post (which connected page or account) before this goes on."
            issues = [i for i in cr.check_variant(
                v["channel"], caption=v.get("caption", ""), hashtags=v.get("hashtags") or [], link=v.get("link", ""),
                title=v.get("title", ""), summary=v.get("summary", ""),
                media_kinds=[m.get("kind") or "image" for m in v.get("media") or []]) if i.severity == "block"]
            if issues:
                return f"{cr.rule(v['channel']).label}: {issues[0].message}"
        return None

    def submit_for_approval(self, company: str, user: str, item: str) -> dict:
        wf.guard(self.d.checks, company, user, "create")
        with self.repo.locked(f"content-item:{item}"):
            row, variants = self._load(company, item)
            if row["status"] != "Draft":
                raise ContentError("Only a draft can be sent for approval.", "content_not_editable", row["status"])
            if not variants:
                raise ContentError("Choose at least one channel for this post.", "content_no_variants")
            problem = self._blocking(variants)
            if problem:
                raise ContentError(problem, "content_blocking_issues")
            self._check_media_approved(company, variants)
            self.repo.update("item", item, status="Pending Approval")
            for v in variants:
                self.repo.update("variant", v["name"], status="Pending Approval")
            self._audit(company, user, "submitted", item, f"revision {row['revision']}")
            self._commit()
        return self.get_item(company, user, item)

    def _check_media_approved(self, company: str, variants: list[dict]) -> None:
        for v in variants:
            for m in v.get("media") or []:
                rev = self.d.catalog.revision(company, m["asset"], int(m["revision"]))
                if rev is None:
                    raise ContentError("A picture in this post cannot be found any more.", "content_media_not_found")
                if not rev.get("approved"):
                    raise ContentError("A picture in this post is no longer approved. Approve it in Media Studio first.",
                                       "content_media_not_approved")

    def reject_item(self, company: str, user: str, item: str, comment: str = "") -> dict:
        wf.guard(self.d.checks, company, user, "approve")
        with self.repo.locked(f"content-item:{item}"):
            row, variants = self._load(company, item)
            if row["status"] != "Pending Approval":
                raise ContentError("Only a post waiting for approval can be sent back.", "content_not_editable", row["status"])
            self.repo.update("item", item, status="Draft", approval_comment=_clip(f"Sent back: {comment}", 500))
            for v in variants:
                self.repo.update("variant", v["name"], status="Draft")
            self._audit(company, user, "sent_back", item, _clip(comment, 150))
            self._commit()
        return self.get_item(company, user, item)

    def approve_item(self, company: str, user: str, item: str, revision: int, comment: str = "",
                     reviewed: bool = False) -> dict:
        """A manager approves the exact revision they looked at. Anything changed since then is refused."""
        wf.guard(self.d.checks, company, user, "approve")
        with self.repo.locked(f"content-item:{item}"):
            row, variants = self._load(company, item)
            if row["status"] not in ("Draft", "Pending Approval"):
                raise ContentError("This post is not waiting for approval.", "content_not_editable", row["status"])
            try:
                seen = int(revision)
            except (TypeError, ValueError):
                seen = 0
            if seen != int(row["revision"]):
                raise ContentError("This post was changed after you opened it. Read the new version, then approve it.",
                                   "content_revision_changed")
            if not variants:
                raise ContentError("Choose at least one channel for this post.", "content_no_variants")
            problem = self._blocking(variants)
            if problem:
                raise ContentError(problem, "content_blocking_issues")
            self._check_media_approved(company, variants)
            human = row.get("human_reviewed_by") or ""
            if row.get("ai_generated") and not human:
                if not reviewed:
                    raise ContentError("This draft was written by AI and nobody has edited it yet. Read it, then confirm "
                                       "you have checked it.", "content_needs_review")
                human = user
            stamp = self.clock()
            fp = wf.fingerprint(company, int(row["revision"]), variants)
            self.repo.update("item", item, status="Approved", approved_revision=int(row["revision"]), approved_by=user,
                             approved_at=stamp, approval_comment=_clip(comment, 500), fingerprint=fp,
                             human_reviewed_by=human, content_hash=wf.content_hash(variants))
            for v in variants:
                self.repo.update("variant", v["name"], status="Approved")
            self._audit(company, user, "approved", item, f"revision {row['revision']}")
            self._commit()
        return self.get_item(company, user, item)

    def _assert_current(self, row: dict, variants: list[dict]) -> None:
        if row["status"] not in ("Approved", "Failed", "Partly Published", "Scheduled"):
            raise ContentError("Approve this post first.", "content_not_approved", row["status"])
        if not wf.approval_current(row, variants):
            raise ContentError("This post was changed after it was approved. Approve it again.", "content_stale_approval")
        if not self.d.checks.user_can(row["company"], row.get("approved_by") or "", "approve"):
            raise ContentError("The person who approved this post can no longer approve it. Ask a manager to approve it again.",
                               "content_stale_approval", "approver lost permission")

    # ------------------------------------------------------------------ schedule and publish
    def schedule_item(self, company: str, user: str, item: str, when) -> dict:
        wf.guard(self.d.checks, company, user, "approve")
        at = cal.parse_future(when, self.tz(company), self.clock())
        return self._start(company, user, item, at)

    def publish_now(self, company: str, user: str, item: str) -> dict:
        wf.guard(self.d.checks, company, user, "approve")
        return self._start(company, user, item, None)

    def _start(self, company: str, user: str, item: str, at: float | None) -> dict:
        with self.repo.locked(f"content-item:{item}"):
            row, variants = self._load(company, item)
            if row["status"] == "Scheduled":
                raise ContentError("This post is already scheduled. Use reschedule to change the time.", "content_not_editable")
            if row["status"] == "Publishing":
                raise ContentError("This post is being sent right now. Try again in a minute.", "content_in_flight")
            if row["status"] in wf.FINAL:
                raise ContentError("This post is finished.", "content_final")
            self._assert_current(row, variants)
            problem = self._blocking(variants)         # an account may have been cleared since the approval
            if problem:
                raise ContentError(problem, "content_blocking_issues")
            updates = self.bridge.start(company, user, row, variants, at)
            if not updates:
                raise ContentError("There is nothing left to send for this post.", "content_not_approved")
            for name, fields in updates.items():
                self.repo.update("variant", name, **fields)
            self._settle(row, self._variants(company, row), planned=at)
            self._audit(company, user, "scheduled" if at else "published_now", item, cal.iso(at) or "now")
            self._commit()
        return self.get_item(company, user, item)

    def _settle(self, row: dict, variants: list[dict], planned: float | None = None) -> str:
        status = wf.derive_item_status(row["status"], [v["status"] for v in variants])
        fields: dict = {}
        if status != row["status"]:
            fields["status"] = status
        if planned:
            fields["planned_at"] = planned
        if fields:
            self.repo.update("item", row["name"], **fields)
        return status

    def _assert_fresh(self, company: str, row: dict, revision, modified) -> None:
        """The page sends what it last saw. If the post moved on since, the person must reload before moving it."""
        stale = ContentError("This post was changed by someone else. Reload it, then try again.", "content_stale")
        if revision not in (None, "") and int(revision) != int(row["revision"]):
            raise stale
        if modified not in (None, "") and row.get("modified"):
            seen = cal.parse_time(modified, self.tz(company))
            if abs(seen - cal.to_epoch(row["modified"])) > 1.0:
                raise stale

    def _assert_places(self, variants: list[dict]) -> None:
        for v in variants:
            if v["status"] in ("Published", "Cancelled"):
                continue
            rule = cr.rule(v["channel"])
            if rule.account_platform and not (v.get("account") or ""):
                raise ContentError(f"{rule.label}: choose where to post (which connected page or account) before moving this post.",
                                   "content_account_invalid")

    def reschedule(self, company: str, user: str, item: str, when, revision=None, modified=None) -> dict:
        wf.guard(self.d.checks, company, user, "create")
        manager = self._is_manager(company, user)
        at = cal.parse_future(when, self.tz(company), self.clock())
        with self.repo.locked(f"content-item:{item}"):
            row, variants = self._load(company, item)
            if row["status"] in ("Scheduled", "Publishing", "Failed", "Partly Published", "Approved"):
                row, variants = self._sync(company, user, row, variants)   # learn what the publisher did before judging
            self._assert_fresh(company, row, revision, modified)
            if row["status"] == "Publishing":
                raise ContentError("This post is being sent right now. Try again in a minute.", "content_in_flight")
            if row["status"] in wf.FINAL or row["status"] not in cal.RESCHEDULABLE:
                raise ContentError("This post can no longer be moved.", "content_final" if row["status"] in wf.FINAL
                                   else "content_not_editable")
            if row["status"] in ("Draft", "Pending Approval"):
                self.repo.update("item", item, planned_at=at)                  # a plan time only; nothing queued
            else:
                if not manager:
                    raise denied("Ask a manager to move an approved post.")
                self._assert_current(row, variants)
                self._assert_places(variants)
                updates = self.bridge.reschedule(company, user, variants, at)
                for name, fields in updates.items():
                    self.repo.update("variant", name, **fields)
                self.repo.update("item", item, planned_at=at)
            self._audit(company, user, "rescheduled", item, cal.iso(at))
            self._commit()
        return self.get_item(company, user, item)

    def cancel_item(self, company: str, user: str, item: str) -> dict:
        wf.guard(self.d.checks, company, user, "create")
        with self.repo.locked(f"content-item:{item}"):
            row, variants = self._load(company, item)
            row, variants = self._sync(company, user, row, variants)
            if row["status"] in wf.FINAL:
                raise ContentError("This post is finished.", "content_final")
            if row["status"] == "Publishing":
                raise ContentError("This post is being sent right now. Try again in a minute.", "content_in_flight")
            if not self._is_manager(company, user) and not (row["status"] == "Draft" and row.get("created_by") == user):
                raise denied("Ask a manager to cancel this post.")
            self.bridge.cancel(company, user, variants)
            for v in variants:
                if v["status"] != "Published":
                    self.repo.update("variant", v["name"], status="Cancelled", scheduled_for=0)
            kept = [v["status"] for v in variants if v["status"] == "Published"]
            self.repo.update("item", item, status="Published" if kept else "Cancelled")
            self._audit(company, user, "cancelled", item)
            self._commit()
        return self.get_item(company, user, item)

    def duplicate_item(self, company: str, user: str, item: str) -> dict:
        wf.guard(self.d.checks, company, user, "create")
        row, variants = self._load(company, item)
        keep = [{k: v.get(k) for k in ("channel", "account", "caption", "hashtags", "link", "title", "summary", "alt_text")}
                | {"media": [{"asset": m["asset"], "revision": m["revision"]} for m in v.get("media") or []]}
                for v in variants]
        title = _clip(f"Copy of {row['title']}" if not row["title"].startswith("Copy of ") else row["title"], MAX_TITLE)
        try:
            parsed = self.parse_variants(company, keep, strict_media=False)
        except ContentError:                                       # an account was disabled since: copy without accounts
            parsed = self.parse_variants(company, [{**k, "account": ""} for k in keep], strict_media=False)
        name = self.repo.create("item", {
            "company": company, "title": title, "status": "Draft", "revision": 1, "approved_revision": 0, "approved_by": "",
            "approved_at": 0, "approval_comment": "", "fingerprint": "", "language": row.get("language") or "English",
            "objective": row.get("objective") or "", "campaign": row.get("campaign") or "", "idea": "", "template": row.get("template") or "",
            "notes": row.get("notes") or "", "planned_at": 0, "created_by": user, "ai_generated": 0, "human_reviewed_by": user,
            "brand_check": {}, "media_requests": [], "content_hash": wf.content_hash(parsed)})
        for v in parsed:
            self.repo.create("variant", {**self._variant_defaults(company, name, "Draft"), **v})
        self._audit(company, user, "duplicated", name, f"from {item}")
        self._commit()
        return self.get_item(company, user, name)

    def mark_posted(self, company: str, user: str, item: str, channel: str, url: str = "") -> dict:
        wf.guard(self.d.checks, company, user, "approve")
        cr.rule(channel)
        url = _clip(url, 500)
        if url and not _URL.match(url):
            raise ContentError("The link to the post must start with http:// or https://.", "content_template_invalid", "url")
        with self.repo.locked(f"content-item:{item}"):
            row, variants = self._load(company, item)
            target = next((v for v in variants if v["channel"] == channel), None)
            if not target or not target.get("manual") or target["status"] not in ("Scheduled", "Approved"):
                raise ContentError("This channel has no post waiting to be posted by hand.", "content_manual_only")
            self.repo.update("variant", target["name"], status="Published", external_url=url, last_error="")
            if target.get("publication"):
                self.d.tasks.close(company, target["publication"])
            self._settle(row, self._variants(company, row))
            self._audit(company, user, "marked_posted", item, channel)
            self._commit()
        return self.get_item(company, user, item)

    # ------------------------------------------------------------------ reads
    def _sync(self, company: str, user: str, row: dict, variants: list[dict]) -> tuple[dict, list[dict]]:
        """Bring variants up to date with the publishing records, then the item status."""
        changed = False
        for v in variants:
            fields = self.bridge.sync(company, user, v)
            if fields:
                self.repo.update("variant", v["name"], **fields)
                changed = True
        if not changed:
            return row, variants
        variants = self._variants(company, row)
        self._settle(row, variants)
        self._commit()
        return self._row(company, row["name"]), variants

    def get_item(self, company: str, user: str, item: str) -> dict:
        wf.guard(self.d.checks, company, user, "view")
        row, variants = self._load(company, item)
        if row["status"] in ("Approved", "Scheduled", "Publishing", "Failed", "Partly Published"):
            row, variants = self._sync(company, user, row, variants)
        return self.item_view(company, user, row, variants)

    def list_items(self, company: str, user: str, status: str = "", channel: str = "", campaign: str = "", q: str = "",
                   page: int = 1, page_size: int = 25) -> dict:
        wf.guard(self.d.checks, company, user, "view")
        if status and status not in SEARCHABLE_STATUSES:
            raise ContentError("Choose a status from the list.", "content_template_invalid", "status")
        if channel:
            cr.rule(channel)
        page, size = max(1, int(page or 1)), max(1, min(int(page_size or 25), 100))
        filters: dict = {}
        if status:
            filters["status"] = status
        if campaign:
            filters["campaign"] = _clip(campaign, 140)
        names: set[str] | None = None
        if channel:
            names = self.repo.channel_item_names(company, channel)
        if q.strip():
            found = self.repo.search_item_names(company, q.strip()[:100])
            names = found if names is None else names & found
        if names is not None:
            filters["name"] = ("in", sorted(names))
        rows, total = self.repo.find("item", company, filters, "", (page - 1) * size, size, "modified desc")
        items = [self.summary(r, self._variants(company, r)) for r in rows if r["company"] == company]
        return {"items": items, "page": page, "page_size": size, "total": total, "has_more": page * size < total}

    def calendar(self, company: str, user: str, start, end, channel: str = "", campaign: str = "") -> dict:
        wf.guard(self.d.checks, company, user, "view")
        tz = self.tz(company)
        return cal.build_calendar(self.repo, self.d.legacy, company, cal.parse_time(start, tz), cal.parse_time(end, tz),
                                  channel, _clip(campaign, 140), tz, self._labels(company))

    def sync_all(self) -> int:
        """Background job: refresh items that are waiting or being sent (all Companies, each with its own checks)."""
        count = 0
        for row in self.repo.items_with_status(("Scheduled", "Publishing")):
            user = row.get("approved_by") or row.get("created_by") or ""
            try:
                self._sync(row["company"], user, row, self._variants(row["company"], row))
                count += 1
            except Exception:  # noqa: BLE001 - one item must not stop the others
                self.repo.rollback()
        return count


def default_service() -> ContentService:
    from reckon_sales_agent.content_studio.frappe_ports import build

    return build()


def sync_all() -> None:
    """Scheduler job (the lead registers it, every 5 minutes): mirror publishing results into Content Items."""
    default_service().sync_all()
