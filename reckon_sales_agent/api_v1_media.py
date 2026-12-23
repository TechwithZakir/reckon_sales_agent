"""Media Studio API (contracts.md section 12): brief in, job out, assets listed, approved by a person, shown from Drive.

Sequence for every endpoint: authenticate, check the role, resolve the Company on the server (no endpoint accepts a
Company from the browser), validate the request, then call the ``MediaService``. The service re-checks Company
ownership, permission and budget. Errors are the typed ``SalesAgentError``s; only their plain-language text reaches the
browser, never ``detail``. Nothing here returns a token, a signed address or media bytes inside JSON; ``asset_file``
streams the file from the customer's Drive through the server.

The service comes from ``default_media_service()`` so tests can replace it. The Frappe-bound helpers (``_company``,
``_user``, ``_roles``) are tiny so tests can replace them too.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from pydantic import ValidationError

from reckon_sales_agent.contracts import MediaGenerationRequest, PermissionDenied, SalesAgentError
from reckon_sales_agent.contracts.media import ApprovalStatus
from reckon_sales_agent.media import playback
from reckon_sales_agent.media.brand import fake_only_warning
from reckon_sales_agent.media.carousel import MAX_SLIDES, MIN_SLIDES

USER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})
MANAGER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser",
                           "System Manager"})
MAX_REFERENCES = 6
MAX_LIST = 100
MAX_COMMENT = 1000
APPROVAL_STATUSES = ("draft", "pending_approval", "approved", "rejected")
_NAME = re.compile(r"^(?!.*\.\.)[\w\-. :]{1,140}$")
# Only these may be shown by the browser; anything else is sent as a plain download, never as a page.
_SAFE_INLINE = playback.INLINE_TYPES
_FIELD_LABELS = {
    "brief": "the description", "asset_type": "the kind of media", "language": "the language",
    "aspect_ratio": "the shape", "reference_asset_ids": "the reference pictures", "budget_limit": "the budget",
    "provider_tier": "the quality level", "idempotency_key": "the request", "campaign": "the campaign",
}


# --------------------------------------------------------------------------- seams (replaced in tests)


def default_media_service():
    """The Media Studio service. Imported here so this module loads without the media package (tests inject a fake)."""
    from reckon_sales_agent.media.service import build_media_service

    return build_media_service()


def _company() -> str:
    from reckon_sales_agent.tenant import current_company

    return current_company()


def _user() -> str:
    return frappe.session.user


def _roles() -> set[str]:
    return set(frappe.get_roles())


def _is_manager() -> bool:
    return _user() == "Administrator" or bool(_roles() & MANAGER_ROLES)


def _is_user() -> bool:
    return _is_manager() or bool(_roles() & USER_ROLES)


# --------------------------------------------------------------------------- guards and helpers


def _require_user() -> None:
    if not _is_user():
        frappe.throw(_("You do not have access to Media Studio."), frappe.PermissionError)


def _require_manager() -> None:
    if not _is_manager():
        frappe.throw(_("Ask a Sales Agent admin or manager to do this."), frappe.PermissionError)


def _call(fn, *args, **kwargs):
    """Run a service call; show only the plain-language message of a typed error."""
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as exc:
        frappe.throw(_(exc.message_for_user), frappe.PermissionError)
    except SalesAgentError as exc:
        frappe.throw(_(exc.message_for_user), frappe.ValidationError)


def _clean_name(value: Any, what: str) -> str:
    text = str(value or "").strip()
    if not _NAME.match(text):
        frappe.throw(_("Choose {0} from the list.").format(_(what)), frappe.ValidationError)
    return text


def _plain_validation(exc: ValidationError) -> str:
    err = exc.errors()[0]
    field = str(err["loc"][-1]) if err.get("loc") else ""
    what = _FIELD_LABELS.get(field, "this form")
    kind = err.get("type", "")
    if field == "brief" and kind.startswith("string_too"):
        if kind == "string_too_short":
            return _("Describe what you want in a few words (at least 3 characters).")
        return _("Keep the description under 4,000 characters.")
    if kind in ("literal_error", "enum"):
        return _("Choose {0} from the list.").format(_(what))
    return _("Please check {0}.").format(_(what))


def _request(brief, asset_type, language, aspect_ratio, campaign, reference_asset_ids, provider_tier, budget_limit,
             idempotency_key) -> MediaGenerationRequest:
    refs = reference_asset_ids
    if isinstance(refs, str):
        import json

        try:
            refs = json.loads(refs or "[]")
        except ValueError:
            refs = []
    refs = [str(r).strip() for r in (refs or []) if str(r).strip()]
    if len(refs) > MAX_REFERENCES:
        frappe.throw(_("Use at most {0} reference pictures.").format(MAX_REFERENCES), frappe.ValidationError)
    for ref in refs:
        _clean_name(ref, "a reference picture")
    budget = None
    if budget_limit not in (None, ""):
        try:
            budget = float(budget_limit)
        except (TypeError, ValueError):
            frappe.throw(_("The budget must be a number."), frappe.ValidationError)
        if budget < 0 or budget > 100000 or budget != budget:
            frappe.throw(_("The budget must be zero or more."), frappe.ValidationError)
    data: dict[str, Any] = {"brief": (brief or "").strip(), "reference_asset_ids": refs, "budget_limit": budget,
                            "campaign": (campaign or "").strip() or None,
                            "idempotency_key": (idempotency_key or "").strip()[:64] or None}
    for key, value in (("asset_type", asset_type), ("language", language), ("aspect_ratio", aspect_ratio),
                       ("provider_tier", provider_tier)):
        if value:
            data[key] = value
    try:
        request = MediaGenerationRequest(**data)
    except ValidationError as exc:
        frappe.throw(_plain_validation(exc), frappe.ValidationError)
    if request.campaign:
        _clean_name(request.campaign, "a campaign")
    return request


def _view(asset) -> dict:
    """What the page may show about an asset: no bytes, no tokens, no addresses. The picture comes from asset_file."""
    data = asset.model_dump(mode="json") if hasattr(asset, "model_dump") else dict(asset)
    data.pop("drive_file_id", None)  # the browser never needs the Drive id; it asks asset_file by name
    return data


def _job_view(job: dict) -> dict:
    """A job as the page shows it. Only known, plain fields pass through."""
    keep = ("name", "job_id", "status", "campaign", "asset_type", "brief", "estimated_cost", "actual_cost", "progress",
            "message", "approval_required", "assets", "created_at", "modified_at", "language", "aspect_ratio", "asset", "usage")
    out = {k: job[k] for k in keep if k in job}
    if isinstance(out.get("message"), str):
        out["message"] = out["message"][:300]
    return out


# --------------------------------------------------------------------------- endpoints


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def create_generation(brief: str, asset_type: str = "image", language: str = "English", aspect_ratio: str = "1:1",
                      campaign: str | None = None, reference_asset_ids=None, provider_tier: str = "standard",
                      budget_limit: float | None = None, idempotency_key: str | None = None) -> dict:
    """Start making media. Returns {job_id, status, estimated_cost, approval_required, trace_id}."""
    _require_user()
    company, user = _company(), _user()
    request = _request(brief, asset_type, language, aspect_ratio, campaign, reference_asset_ids, provider_tier,
                       budget_limit, idempotency_key)
    ref = _call(default_media_service().create_generation, company, user, request)
    return ref.model_dump(mode="json")


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def estimate_cost(brief: str, asset_type: str = "image", language: str = "English", aspect_ratio: str = "1:1",
                  campaign: str | None = None, reference_asset_ids=None, provider_tier: str = "standard",
                  budget_limit: float | None = None) -> dict:
    """The expected cost before anything is made. The service may not offer an estimate yet: then ``available`` is False."""
    _require_user()
    company, user = _company(), _user()
    request = _request(brief, asset_type, language, aspect_ratio, campaign, reference_asset_ids, provider_tier,
                       budget_limit, None)
    service = default_media_service()
    method = getattr(service, "estimate_cost", None)
    if method is None:
        return {"available": False, "estimated_cost": 0.0}
    value = _call(method, company, user, request)
    if not isinstance(value, dict):
        return {"available": True, "estimated_cost": round(float(value or 0.0), 4), "items": []}
    out = {"available": bool(value.get("available", True)), "estimated_cost": round(float(value.get("estimated_cost") or 0.0), 4),
           "items": [{"label": str(i.get("label") or "")[:60], "unit_cost": round(float(i.get("unit_cost") or 0.0), 4)}
                     for i in (value.get("per_item") or [])][:MAX_SLIDES]}
    for key in ("within_budget",):
        if key in value:
            out[key] = bool(value[key])
    if "remaining_budget" in value:
        out["remaining_budget"] = round(float(value["remaining_budget"] or 0.0), 4)
    if value.get("reason"):
        out["reason"] = str(value["reason"])[:300]
    return out


def _slides(value: Any) -> int:
    try:
        count = int(value)
    except (TypeError, ValueError):
        count = 5
    if not MIN_SLIDES <= count <= MAX_SLIDES:
        frappe.throw(_("A carousel needs between {0} and {1} slides.").format(MIN_SLIDES, MAX_SLIDES), frappe.ValidationError)
    return count


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def preview_carousel(brief: str, language: str = "English", aspect_ratio: str = "1:1", campaign: str | None = None,
                     provider_tier: str = "standard", slide_count: int = 5) -> dict:
    """The slide list and its price before anything is made or spent. Needs a service that can plan slides."""
    _require_user()
    request = _request(brief, "carousel", language, aspect_ratio, campaign, None, provider_tier, None, None)
    method = getattr(default_media_service(), "plan_carousel_preview", None)
    if method is None:
        return {"available": False, "slides": [], "estimated_cost": 0.0}
    data = _call(method, _company(), _user(), request, _slides(slide_count))
    slides = [{"number": s.get("number"), "title": str(s.get("title") or "")[:80], "body": str(s.get("body") or "")[:200]}
              for s in (data.get("slides") or [])]
    return {"available": True, "slides": slides, "estimated_cost": round(float(data.get("estimated_cost") or 0.0), 4)}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def create_carousel(brief: str, language: str = "English", aspect_ratio: str = "1:1", campaign: str | None = None,
                    reference_asset_ids=None, provider_tier: str = "standard", budget_limit: float | None = None,
                    idempotency_key: str | None = None, slide_count: int = 5) -> dict:
    """Start a set of slides with a chosen number of slides. Same checks as ``create_generation``."""
    _require_user()
    request = _request(brief, "carousel", language, aspect_ratio, campaign, reference_asset_ids, provider_tier,
                       budget_limit, idempotency_key)
    method = getattr(default_media_service(), "create_carousel", None)
    if method is None:
        return _call(default_media_service().create_generation, _company(), _user(), request).model_dump(mode="json")
    return _call(method, _company(), _user(), request, _slides(slide_count)).model_dump(mode="json")


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def create_variation(asset: str, change_request: str, idempotency_key: str | None = None) -> dict:
    """A new version made from a saved picture. The old version is never overwritten; the new one waits for approval."""
    _require_user()
    asset = _clean_name(asset, "a picture")
    text = (change_request or "").strip()
    if len(text) < 3 or len(text) > 4000:
        frappe.throw(_("Describe what to change in a few words (at least 3 characters)."), frappe.ValidationError)
    method = getattr(default_media_service(), "create_variation", None)
    if method is None:
        frappe.throw(_("Variations are not available yet."), frappe.ValidationError)
    return _call(method, _company(), _user(), asset, text, (idempotency_key or "").strip()[:64] or None).model_dump(mode="json")


@frappe.whitelist(methods=["GET"])
def get_job(job_id: str) -> dict:
    _require_user()
    job_id = _clean_name(job_id, "a job")
    return _job_view(_call(default_media_service().get_job, _company(), _user(), job_id))


@frappe.whitelist(methods=["POST"])
def cancel_job(job_id: str) -> dict:
    _require_user()
    job_id = _clean_name(job_id, "a job")
    return _call(default_media_service().cancel_job, _company(), _user(), job_id).model_dump(mode="json")


@frappe.whitelist(methods=["GET"])
def list_assets(campaign: str | None = None, approval_status: str | None = None, limit: int = 50) -> list[dict]:
    _require_user()
    campaign = _clean_name(campaign, "a campaign") if campaign else None
    if approval_status and approval_status not in APPROVAL_STATUSES:
        frappe.throw(_("Choose a status from the list."), frappe.ValidationError)
    try:
        size = max(1, min(int(limit), MAX_LIST))
    except (TypeError, ValueError):
        size = 50
    rows = _call(default_media_service().list_assets, _company(), _user(), campaign=campaign,
                 approval_status=approval_status, limit=size)
    return [_view(a) for a in rows][:size]


@frappe.whitelist(methods=["GET"])
def get_asset(asset: str) -> dict:
    _require_user()
    asset = _clean_name(asset, "a picture")
    return _view(_call(default_media_service().get_asset, _company(), _user(), asset))


@frappe.whitelist(methods=["POST"])
def decide_approval(asset: str, revision: int, decision: str, comment: str = "") -> dict:
    """Approve or reject one revision. A person decides; only admins and managers may."""
    _require_manager()
    asset = _clean_name(asset, "a picture")
    if decision not in ("approve", "reject"):
        frappe.throw(_("Choose approve or reject."), frappe.ValidationError)
    try:
        number = int(revision)
    except (TypeError, ValueError):
        number = 0
    if number < 1:
        frappe.throw(_("Choose which version you are deciding on."), frappe.ValidationError)
    comment = (comment or "").strip()
    if len(comment) > MAX_COMMENT:
        frappe.throw(_("Keep the comment under {0} characters.").format(MAX_COMMENT), frappe.ValidationError)
    if decision == "reject" and not comment:
        frappe.throw(_("Say briefly why you are rejecting it, so the next try can be better."), frappe.ValidationError)
    view = _call(default_media_service().decide_approval, _company(), _user(), asset, number, decision, comment)
    return _view(view)


def _chunks(opened: Any) -> Iterable[bytes]:
    """Accept what the service returns: an iterator of bytes, bytes, or an object holding one."""
    for attr in ("chunks", "stream", "content", "data"):
        inner = getattr(opened, attr, None)
        if inner is not None:
            return _chunks(inner)
    if isinstance(opened, (bytes, bytearray)):
        return [bytes(opened)]
    return opened


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^\w.\- ]", "_", str(name or "file"))[:120].strip(" .") or "file"
    return cleaned


@frappe.whitelist(methods=["GET"])
def asset_file(asset: str, download: int = 0, revision: int | None = None):
    """The file itself, streamed from the customer's Drive. Headers carry only the type and a safe file name.

    ``revision`` picks an older version; without it the newest is sent. The service checks the Company and permission.
    """
    from werkzeug.wrappers import Response

    _require_user()
    asset = _clean_name(asset, "a picture")
    number = _revision_number(revision) if revision not in (None, "", 0, "0") else None
    company, user = _company(), _user()
    service = default_media_service()
    view = _call(service.get_asset, company, user, asset)  # permission and Company checked first
    opened = _call(service.open_asset, company, user, asset, number) if number else \
        _call(service.open_asset, company, user, asset)
    mime, inline = playback.serve_type(view.mime_type)
    attach = str(download) in ("1", "true", "True") or not inline
    size = getattr(opened, "size", None)
    size = size if isinstance(size, int) else None
    kind = playback.kind_for(getattr(view, "asset_type", None), view.mime_type, view.filename)
    request = getattr(frappe, "request", None)
    header = request.headers.get("Range") if request is not None else None
    plan = playback.plan_range(header, size, allow=(not attach) and kind in playback.RANGE_KINDS)
    if plan.status == 416:
        response = Response(b"", status=416)
        response.headers["Content-Range"] = plan.headers["Content-Range"]
        return response
    chunks = _chunks(opened)
    if plan.status == 206:
        chunks = playback.slice_chunks(chunks, plan.start or 0, plan.end)
    response = Response(chunks, status=plan.status, mimetype=mime, direct_passthrough=True)
    response.headers["Content-Disposition"] = f'{"attachment" if attach else "inline"}; filename="{_safe_filename(view.filename)}"'
    response.headers["Accept-Ranges"] = "bytes" if kind in playback.RANGE_KINDS else "none"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    # A PDF needs the browser's own viewer, which a sandboxed page would block; every other type is fully sandboxed.
    response.headers["Content-Security-Policy"] = "default-src 'none'" if mime == "application/pdf" and not attach \
        else "default-src 'none'; sandbox"
    for key, value in plan.headers.items():
        response.headers[key] = value
    return response


def _revision_number(value: Any) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 0
    if not 1 <= number <= 10000:
        frappe.throw(_("Choose a version from the list."), frappe.ValidationError)
    return number


@frappe.whitelist(methods=["GET"])
def get_versions(asset: str) -> dict:
    """The versions of one picture or video, newest first, so an older one can be viewed or downloaded.

    ``{current, versions: [{revision, approval_status?, change_description?}]}``. Uses the service's own list when it has
    one; otherwise every number from 1 to the newest (a number with no stored file simply does not open).
    """
    _require_user()
    asset = _clean_name(asset, "a picture")
    company, user = _company(), _user()
    service = default_media_service()
    view = _call(service.get_asset, company, user, asset)
    current = int(getattr(view, "revision", 1) or 1)
    lister = getattr(service, "list_revisions", None)
    rows: list[dict] = []
    if callable(lister):
        for row in _call(lister, company, user, asset) or []:
            data = row.model_dump(mode="json") if hasattr(row, "model_dump") else dict(row)
            if data.get("revision"):
                rows.append({k: data[k] for k in ("revision", "approval_status", "change_description") if k in data})
    if not rows:
        rows = [{"revision": n} for n in range(1, current + 1)]
    rows.sort(key=lambda r: int(r["revision"]), reverse=True)
    return {"current": current, "versions": rows[:100]}


@frappe.whitelist(methods=["GET"])
def approval_inbox(limit: int = 50) -> list[dict]:
    """Media waiting for a person's decision, for the Approval Inbox. Same rules as list_assets."""
    _require_manager()
    status: ApprovalStatus = "pending_approval"
    try:
        size = max(1, min(int(limit), MAX_LIST))
    except (TypeError, ValueError):
        size = 50
    service, company = default_media_service(), _company()
    rows = _call(service.list_assets, company, _user(), approval_status=status, limit=size)
    # A draft whose temporary file expired cannot be previewed or approved: leave it out instead of offering Approve.
    return [_view(a) for a in rows if _draft_still_there(service, company, a)][:size]


def _draft_still_there(service, company: str, asset) -> bool:
    check = getattr(service, "draft_available", None)
    if check is None:
        return True
    try:
        return bool(check(company, asset.name))
    except Exception:  # noqa: BLE001 - when in doubt keep it listed; approving still re-checks
        return True


# --------------------------------------------------------------------------- run log (what a job did, used and cost)


def _run_log(company: str, run_doctype: str, run_name: str) -> dict:
    """Seam: steps and totals from the Frappe store (replaced in tests)."""
    from reckon_sales_agent.media import runlog_frappe

    return runlog_frappe.run_log(company, run_doctype, run_name)


def _job_company(run_doctype: str, run_name: str) -> str | None:
    """Seam: the Company that owns a job, read from the database."""
    return frappe.db.get_value(run_doctype, run_name, "company")


@frappe.whitelist(methods=["GET"])
def get_playback(job_id: str = "", job_type: str = "media", asset: str = "") -> dict:
    """What can be played or opened for one job or one saved item: ``{items: [...], message, status}``.

    The browser gets asset names only, never a Drive link: it plays each item through ``asset_file``. The Company is the
    person's own (resolved here); a job or item of another Company answers like one that does not exist. An empty list
    carries a plain sentence saying why, such as "This video is still being made".
    """
    _require_user()
    company, user = _company(), _user()
    service = default_media_service()
    status, names, kind, slides = "", [], "image", {}
    if job_id:
        job_id = _clean_name(job_id, "a job")
        is_video = str(job_type) == "video"
        owner = _job_company("Video Generation Job" if is_video else "Media Generation Job", job_id)
        if not owner or owner != company:
            frappe.throw(_("That job cannot be found."), frappe.PermissionError)
        kind = "video" if is_video else "image"
        if is_video:
            from reckon_sales_agent import api_v1_video

            service = api_v1_video.media_api.default_media_service()
            job = _call(api_v1_video.default_video_service().get_job, company, user, job_id)
        else:
            job = _call(service.get_job, company, user, job_id)
        status = str(job.get("status") or "")
        slides = {s["asset"]: s.get("slide") for s in (job.get("slides") or []) if s.get("asset")}
        names = list(slides) or \
            [n for n in (job.get("assets") or []) if n] or ([job["asset"]] if job.get("asset") else [])
    elif asset:
        names = [_clean_name(asset, "a picture")]
    else:
        frappe.throw(_("Choose a job or a picture."), frappe.ValidationError)
    drive_ok = _drive_connected(service, company)
    items = []
    for name in names[:MAX_SLIDES + 5]:
        view = _call(service.get_asset, company, user, name)  # permission and Company checked per item
        data = view.model_dump(mode="json") if hasattr(view, "model_dump") else dict(view)
        extra = data.get("extra") or {}
        data["slide"] = slides.get(name) or data.get("slide") or extra.get("slide")
        item = playback.build_item(data, _can_download(name), drive_ok, _has_file(service, company, name, data)).as_dict()
        item["message"] = _(item["message"]) if item["message"] else ""
        items.append(item)
    items.sort(key=lambda i: (i["slide"] is None, i["slide"] or 0))
    message = ""
    if not items:
        blocked = playback.drive_message(drive_ok)
        sentence, what = playback.empty_parts(kind, status)
        message = _(blocked) if blocked else _(sentence).format(_(what))
    return {"items": items, "message": message, "status": status}


def _drive_connected(service, company: str) -> bool | None:
    """Seam: True or False when the storage service can say; None when it cannot (then nothing is claimed)."""
    storage = getattr(service, "storage", None)
    try:
        return storage.connection_status(company) == "connected" if storage is not None else None
    except Exception:  # noqa: BLE001 - a status check must never break the page
        return None


def _has_file(service, company: str, asset: str, data: dict) -> bool | None:
    """Seam: False when the item has no Drive file and no waiting draft; None when that cannot be told."""
    if data.get("drive_file_id"):
        return True
    check = getattr(service, "draft_available", None)
    if check is None:
        return None
    try:
        return bool(check(company, asset))
    except Exception:  # noqa: BLE001 - never break the page for this check
        return None


def _can_download(asset: str) -> bool:
    """Seam: whether this person may download the file (they can read the record)."""
    try:
        return bool(frappe.has_permission("Media Asset", "read", asset))
    except Exception:  # noqa: BLE001
        return False


@frappe.whitelist(methods=["GET"])
def get_run_log(job_id: str, job_type: str = "media") -> dict:
    """The step-by-step log of one picture, carousel or video job: provider, model, effort, tokens, cost, time, retries and
    a plain sentence for every step, with the totals. Only the person's own Company; a job of another Company answers
    exactly like a job that does not exist."""
    _require_user()
    job_id = _clean_name(job_id, "a job")
    doctype = "Video Generation Job" if str(job_type) == "video" else "Media Generation Job"
    owner = _job_company(doctype, job_id)
    if not owner or (owner != _company() and not _is_platform_staff()):
        frappe.throw(_("That job cannot be found."), frappe.PermissionError)
    return _run_log(owner, doctype, job_id)


def _is_platform_staff() -> bool:
    """Platform staff (vendor roles) may read any Company's log; everyone else only their own."""
    from reckon_sales_agent.tenant import is_system_actor

    return bool(is_system_actor())


# --------------------------------------------------------------------------- job list (RSA-5xx: survives a refresh)


JOB_STATUSES = ("queued", "generating", "quality_check", "needs_review", "uploading", "completed", "failed", "cancelled")


@frappe.whitelist(methods=["GET"])
def list_jobs(status: str | None = None, limit: int = 20) -> dict:
    """The person's recent jobs from the server, so the list survives a refresh and another browser.

    ``available`` is False when the service has no job list yet; the page then falls back to the ids it remembers.
    """
    _require_user()
    if status and status not in JOB_STATUSES:
        frappe.throw(_("Choose a status from the list."), frappe.ValidationError)
    try:
        size = max(1, min(int(limit), MAX_LIST))
    except (TypeError, ValueError):
        size = 20
    method = getattr(default_media_service(), "list_jobs", None)
    if method is None:
        return {"available": False, "jobs": []}
    rows = _call(method, _company(), _user(), limit=size, status=status or None)
    return {"available": True, "jobs": [_job_view(j) for j in (rows or [])][:size]}


# --------------------------------------------------------------------------- Brand Profile screen (design phase 3)

BRAND = "Brand Profile"
LOGO_POSITIONS = ("bottom_right", "bottom_left", "top_right", "top_left", "centre")
_HEX_LINE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_PROVIDER = re.compile(r"^[a-z0-9_\-]{2,40}$")
_BRAND_TEXT = {"brand_name": 140, "tone": 300}


def _read_brand(company: str) -> dict | None:
    if not frappe.db.exists(BRAND, company):
        return None
    return frappe.db.get_value(BRAND, company, "*", as_dict=True)


def _write_brand(company: str, values: dict) -> None:
    existing = bool(frappe.db.exists(BRAND, company))
    if existing:
        doc = frappe.get_doc(BRAND, company)
        doc.update(values)
    else:
        doc = frappe.get_doc({"doctype": BRAND, "company": company, **values})
    doc.flags.ignore_permissions = True  # the role and the Company were checked by the caller
    doc.save() if existing else doc.insert()
    frappe.db.commit()


def _provider_choices() -> list[dict]:
    """The AI services this site has switched on for pictures and video: ``[{key, label}]``. Names only, no prices."""
    seen: dict[str, str] = {}
    for row in frappe.get_all("Model Registry", filters={"enabled": 1, "capability": ["in", ["image", "video"]]},
                              fields=["provider", "display_name"]):
        key = str(row.get("provider") or "").strip().lower()
        if _PROVIDER.match(key) and key not in seen:
            seen[key] = str(row.get("display_name") or key)[:80]
    return [{"key": k, "label": v} for k, v in sorted(seen.items())]


def _lines(value: Any) -> list[str]:
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            import json

            try:
                value = json.loads(text)
            except ValueError:
                value = text.splitlines()
        else:
            value = text.splitlines()
    return [str(v).strip() for v in (value or []) if str(v).strip()]


@frappe.whitelist(methods=["GET"])
def get_brand_profile() -> dict:
    """The business's brand rules, in the form the Brand screen edits. No Drive ids: only whether a logo is set."""
    _require_user()
    row = _read_brand(_company()) or {}
    return {
        "exists": bool(row),
        "can_edit": _is_manager(),
        "brand_name": row.get("brand_name") or "",
        "colours": _lines(row.get("colours")),
        "tone": row.get("tone") or "",
        "do_rules": _lines(row.get("do_rules")),
        "dont_rules": _lines(row.get("dont_rules")),
        "banned_claims": _lines(row.get("banned_claims")),
        "logo_required": bool(row.get("logo_required")),
        "logo_set": bool(row.get("logo_drive_file_id")),
        "business_logo_available": _is_manager() and _business_logo_available(_company()),
        "logo_position": row.get("logo_position") or "bottom_right",
        "logo_scale_pct": float(row.get("logo_scale_pct") or 18),
        "logo_margin_pct": float(row.get("logo_margin_pct") or 5),
        "monthly_media_budget": float(row.get("monthly_media_budget") or 0),
        "allowed_providers": _lines(row.get("allowed_providers")),
        "allow_cross_retention": bool(row.get("allow_cross_retention")),
        "provider_choices": _provider_choices(),
        "services_warning": fake_only_warning(_lines(row.get("allowed_providers"))),
    }


def _business_logo_available(company: str) -> bool:
    from reckon_sales_agent.media import business_logo_frappe

    return bool(business_logo_frappe.record(company))


def _set_logo(company: str, data: bytes, source: str) -> dict:
    """Save checked logo bytes to the Company's Drive, make it the brand logo and write down who did it."""
    from reckon_sales_agent.media.brand_logo import save_logo
    from reckon_sales_agent.usage import log_activity

    service = default_media_service()
    file_id = _call(save_logo, company, data, service.storage, service.workspaces)
    log_activity(company, "brand_logo_set", None, f"Brand logo set from {source}.")
    _write_brand(company, {"logo_drive_file_id": file_id})
    return get_brand_profile()


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=3600)
def upload_brand_logo(logo: str) -> dict:
    """Use a logo file chosen on the Brand screen. Admins and managers only. The file is checked by its content."""
    _require_manager()
    from reckon_sales_agent.media.brand_logo import decode_upload

    return _set_logo(_company(), _call(decode_upload, logo), "an uploaded file")


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=3600)
def use_business_logo() -> dict:
    """Use the logo already set on the signed-in person's Company record. Admins and managers only."""
    _require_manager()
    from reckon_sales_agent.media import business_logo_frappe

    company = _company()
    return _set_logo(company, _call(business_logo_frappe.read, company), "the business record")


@frappe.whitelist(methods=["GET"])
def get_brand_logo():
    """A preview of the logo that is set, streamed from the Company's Drive. Any Sales Agent user of the Company."""
    from werkzeug.wrappers import Response

    from reckon_sales_agent.media.brand_logo import MAX_LOGO_BYTES
    from reckon_sales_agent.media.quality import sniff

    _require_user()
    company = _company()
    file_id = (_read_brand(company) or {}).get("logo_drive_file_id")
    if not file_id:
        frappe.throw(_("No logo is set."), frappe.DoesNotExistError)
    data = bytearray()
    for chunk in _call(default_media_service().storage.open_stream, company, file_id):    # checks the owner
        data += chunk
        if len(data) > MAX_LOGO_BYTES:
            frappe.throw(_("The logo file is empty or larger than 5 MB."), frappe.ValidationError)
    mime = _call(sniff, bytes(data))[0]
    response = Response(bytes(data), mimetype=mime)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


def _logo_from_asset(asset: str) -> str:
    """The Drive id of one of this business's own approved pictures, resolved on the server. Never typed in a form."""
    view = _call(default_media_service().get_asset, _company(), _user(), _clean_name(asset, "a picture"))
    if view.asset_type != "image" or view.approval_status != "approved":
        frappe.throw(_("Choose an approved picture for the logo."), frappe.ValidationError)
    return view.drive_file_id


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def save_brand_profile(brand_name: str = "", colours=None, tone: str = "", do_rules=None, dont_rules=None,
                       banned_claims=None, logo_required: int = 0, logo_asset: str | None = None, clear_logo: int = 0,
                       logo_position: str = "bottom_right", logo_scale_pct: float = 18, logo_margin_pct: float = 5,
                       monthly_media_budget: float | None = None, allowed_providers=None,
                       allow_cross_retention: int = 0) -> dict:
    """Save the brand rules. Admins and managers only. Every value is checked here, not just in the page."""
    _require_manager()
    from reckon_sales_agent.media.brand import BrandRules

    hexes = _lines(colours)
    if any(not _HEX_LINE.match(c) for c in hexes):
        frappe.throw(_("Colours must look like #1A2B3C."), frappe.ValidationError)
    if len(hexes) > 8:
        frappe.throw(_("Use at most 8 colours."), frappe.ValidationError)
    if logo_position not in LOGO_POSITIONS:
        frappe.throw(_("Choose the logo position from the list."), frappe.ValidationError)
    try:
        scale, margin = float(logo_scale_pct), float(logo_margin_pct)
        budget = None if monthly_media_budget in (None, "") else float(monthly_media_budget)
    except (TypeError, ValueError):
        frappe.throw(_("Please check the numbers."), frappe.ValidationError)
    if not (5 <= scale <= 50 and 0 <= margin <= 20):
        frappe.throw(_("The logo must be 5 to 50 percent of the picture wide, with a margin of 0 to 20 percent."),
                     frappe.ValidationError)
    if budget is not None and not (0 <= budget <= 1000000):
        frappe.throw(_("The budget must be zero or more."), frappe.ValidationError)
    allowed = [p.lower() for p in _lines(allowed_providers)]
    known = {c["key"] for c in _provider_choices()}
    if any(p not in known for p in allowed):
        frappe.throw(_("Choose the services from the list."), frappe.ValidationError)
    for key, limit in _BRAND_TEXT.items():
        if len(str({"brand_name": brand_name, "tone": tone}[key] or "")) > limit:
            frappe.throw(_("Please shorten the text."), frappe.ValidationError)
    rules = {"do": _lines(do_rules), "dont": _lines(dont_rules), "claims": _lines(banned_claims)}
    try:
        BrandRules(colours=hexes, tone=tone or "", do=rules["do"], dont=rules["dont"], banned_claims=rules["claims"])
    except ValidationError:
        frappe.throw(_("Please check the brand rules."), frappe.ValidationError)
    values = {
        "brand_name": (brand_name or "").strip()[:140], "colours": "\n".join(hexes), "tone": (tone or "").strip()[:300],
        "do_rules": "\n".join(rules["do"]), "dont_rules": "\n".join(rules["dont"]),
        "banned_claims": "\n".join(rules["claims"]), "logo_required": 1 if str(logo_required) in ("1", "true", "True") else 0,
        "logo_position": logo_position, "logo_scale_pct": scale, "logo_margin_pct": margin,
        "monthly_media_budget": budget, "allowed_providers": "\n".join(allowed),
        "allow_cross_retention": 1 if str(allow_cross_retention) in ("1", "true", "True") else 0,
    }
    if str(clear_logo) in ("1", "true", "True"):
        values["logo_drive_file_id"] = ""
    elif logo_asset:
        values["logo_drive_file_id"] = _logo_from_asset(logo_asset)
    _write_brand(_company(), values)
    return get_brand_profile()


# --------------------------------------------------------------------------- cost and usage overview


def _usage_overview(company: str, period: str, limit: float) -> dict:
    """Seam: the month's totals from the usage ledger (pure ``usage_media.overview`` over the Frappe store)."""
    from reckon_sales_agent.media import usage_media
    from reckon_sales_agent.media.frappe_ports import FrappeBudgetStore

    return usage_media.overview(FrappeBudgetStore(), company, period, limit)


_PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


@frappe.whitelist(methods=["GET"])
def get_usage_overview(period: str | None = None) -> dict:
    """What picture and video making cost this month, in plain money. Managers only. No provider or model names.

    ``{period, currency, monthly_limit, spent, remaining, actual, waiting, pictures_and_videos, by_kind: [{kind, amount}]}``.
    """
    _require_manager()
    company = _company()
    if period in (None, ""):
        from frappe.utils import nowdate

        period = nowdate()[:7]
    if not _PERIOD.match(str(period)):
        frappe.throw(_("Choose a month like 2026-12."), frappe.ValidationError)
    brand = _read_brand(company) or {}
    limit = float(brand.get("monthly_media_budget") or 0) or float(frappe.conf.get("rsa_media_monthly_budget") or 5.0)
    data = _usage_overview(company, str(period), limit)
    kinds = [{"kind": str(k), "amount": round(float(v), 4)} for k, v in sorted((data.get("by_category") or {}).items())]
    return {"period": str(period), "currency": "USD", "monthly_limit": round(limit, 2),
            "spent": round(float(data.get("total_counted") or 0), 4), "remaining": round(float(data.get("remaining") or 0), 4),
            "actual": round(float(data.get("actual") or 0), 4), "waiting": round(float(data.get("reserved_estimate") or 0), 4),
            "pictures_and_videos": int(data.get("images") or 0), "by_kind": kinds, "ai": _ai_summary(company, str(period))}


def _ai_summary(company: str, period: str) -> dict:
    """What the AI itself cost this month (tokens and dollars per model), from the run log. Not part of the picture budget."""
    try:
        from reckon_sales_agent.media import runlog_frappe

        return runlog_frappe.company_summary(company, period)
    except Exception:  # noqa: BLE001 - the page still shows the picture costs
        return {"available": False}
