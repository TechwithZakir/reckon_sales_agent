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
_SAFE_INLINE = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif", "video/mp4", "audio/mpeg"})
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
            "message", "approval_required", "assets", "created_at", "modified_at", "language", "aspect_ratio")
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
    amount = float(value.get("estimated_cost", 0.0) if isinstance(value, dict) else value or 0.0)
    return {"available": True, "estimated_cost": round(amount, 4)}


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
def asset_file(asset: str, download: int = 0):
    """The file itself, streamed from the customer's Drive. Headers carry only the type and a safe file name."""
    from werkzeug.wrappers import Response

    _require_user()
    asset = _clean_name(asset, "a picture")
    company, user = _company(), _user()
    service = default_media_service()
    view = _call(service.get_asset, company, user, asset)  # permission and Company checked first
    opened = _call(service.open_asset, company, user, asset)
    mime = view.mime_type if view.mime_type in _SAFE_INLINE else "application/octet-stream"
    disposition = "attachment" if str(download) in ("1", "true", "True") or mime == "application/octet-stream" \
        else "inline"
    response = Response(_chunks(opened), status=200, mimetype=mime, direct_passthrough=True)
    response.headers["Content-Disposition"] = f'{disposition}; filename="{_safe_filename(view.filename)}"'
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


@frappe.whitelist(methods=["GET"])
def approval_inbox(limit: int = 50) -> list[dict]:
    """Media waiting for a person's decision, for the Approval Inbox. Same rules as list_assets."""
    _require_manager()
    status: ApprovalStatus = "pending_approval"
    try:
        size = max(1, min(int(limit), MAX_LIST))
    except (TypeError, ValueError):
        size = 50
    rows = _call(default_media_service().list_assets, _company(), _user(), approval_status=status, limit=size)
    return [_view(a) for a in rows][:size]
