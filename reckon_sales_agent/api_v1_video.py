"""Video Studio API (contracts.md section 13): describe a video, review the storyboard, approve the spend, watch it, retry a scene.

Same sequence as ``api_v1_media``: authenticate, check the role, resolve the Company on the server (no endpoint accepts a
Company from the browser), validate, then call the ``VideoService``, which re-checks Company ownership, permission and
budget. Only the plain-language text of a typed error reaches the browser, never ``detail``.

Two approvals exist and both are for a person with a manager role:
  * ``approve_storyboard`` releases the scene spend (nothing is paid for before it);
  * the finished video is approved or rejected through ``api_v1_media.decide_approval`` (not duplicated here).

Finished and pending videos are Media assets with ``asset_type == "video"``. The Media service cannot filter by type,
so ``list_videos`` filters here. ``video_file`` streams from the customer's Drive through the server and never exposes a
Drive id, token or signed address.

The service comes from ``default_video_service()`` so tests can replace it.
"""

from __future__ import annotations

import json
import re
from typing import Any

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from pydantic import ValidationError

from reckon_sales_agent import api_v1_media as media_api
from reckon_sales_agent.contracts import PermissionDenied, SalesAgentError
from reckon_sales_agent.contracts.video import (
    MAX_SCENES,
    MAX_TOTAL_SECONDS,
    Storyboard,
    VideoRequest,
)

USER_ROLES = media_api.USER_ROLES
MANAGER_ROLES = media_api.MANAGER_ROLES
MAX_REFERENCES = 6
MAX_LIST = 100
_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")
_FIELD_LABELS = {
    "brief": "the description", "language": "the language", "aspect_ratio": "the shape",
    "target_seconds": "the length", "with_voiceover": "the voiceover choice", "with_subtitles": "the subtitles choice",
    "provider_tier": "the quality level", "budget_limit": "the budget", "campaign": "the campaign",
    "title": "the title", "seconds": "the seconds", "visual_prompt": "the picture description",
    "narration": "the spoken words", "scenes": "the scenes", "no": "the scene number",
}


# --------------------------------------------------------------------------- seams (replaced in tests)


def default_video_service():
    """The video service. Imported here so this module loads without the video package (tests inject a fake)."""
    from reckon_sales_agent.media.video.service import build_video_service

    return build_video_service()


def _company() -> str:
    return media_api._company()


def _user() -> str:
    return media_api._user()


def _is_manager() -> bool:
    return media_api._is_manager()


def _is_user() -> bool:
    return media_api._is_user()


# --------------------------------------------------------------------------- guards and helpers


def _require_user() -> None:
    if not _is_user():
        frappe.throw(_("You do not have access to Video Studio."), frappe.PermissionError)


def _require_manager() -> None:
    if not _is_manager():
        frappe.throw(_("Ask a Sales Agent admin or manager to do this."), frappe.PermissionError)


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as exc:
        frappe.throw(_(exc.message_for_user), frappe.PermissionError)
    except SalesAgentError as exc:
        frappe.throw(_(exc.message_for_user), frappe.ValidationError)


def _plain_validation(exc: ValidationError) -> str:
    err = exc.errors()[0]
    field = str(err["loc"][-1]) if err.get("loc") else ""
    kind = err.get("type", "")
    what = _FIELD_LABELS.get(field, "this form")
    if field == "brief" and kind == "string_too_short":
        return _("Describe the video in a few words (at least 3 characters).")
    if field == "brief" and kind == "string_too_long":
        return _("Keep the description under 4,000 characters.")
    if field == "target_seconds":
        return _("Choose a length between 5 and {0} seconds.").format(int(MAX_TOTAL_SECONDS))
    if field == "seconds":
        return _("Each scene must last more than 0 and at most 10 seconds.")
    if field == "scenes" or kind == "value_error":
        return _("Check the scenes: they must be numbered in order and add up to at most {0} seconds.").format(
            int(MAX_TOTAL_SECONDS))
    if kind in ("literal_error", "enum"):
        return _("Choose {0} from the list.").format(_(what))
    return _("Please check {0}.").format(_(what))


def _flag(value: Any, default: bool = True) -> bool:
    if value is None or value == "":
        return default
    return str(value).lower() in ("1", "true", "yes", "on")


def _number(value: Any, what: str, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        frappe.throw(_("{0} must be a number.").format(_(what).capitalize()), frappe.ValidationError)
    if number != number or number < low or number > high:
        frappe.throw(_("{0} is out of range.").format(_(what).capitalize()), frappe.ValidationError)
    return number


def _request(brief, language, aspect_ratio, target_seconds, with_voiceover, with_subtitles, campaign, reference_asset_ids,
             provider_tier, budget_limit, idempotency_key) -> VideoRequest:
    refs = reference_asset_ids
    if isinstance(refs, str):
        try:
            refs = json.loads(refs or "[]")
        except ValueError:
            refs = []
    refs = [str(r).strip() for r in (refs or []) if str(r).strip()]
    if len(refs) > MAX_REFERENCES:
        frappe.throw(_("Use at most {0} reference pictures.").format(MAX_REFERENCES), frappe.ValidationError)
    for ref in refs:
        media_api._clean_name(ref, "a reference picture")
    budget = None
    if budget_limit not in (None, ""):
        budget = _number(budget_limit, "the budget", 0, 100000)
    data: dict[str, Any] = {
        "brief": (brief or "").strip(), "reference_asset_ids": refs, "budget_limit": budget,
        "campaign": (campaign or "").strip() or None, "idempotency_key": (idempotency_key or "").strip()[:64] or None,
        "with_voiceover": _flag(with_voiceover), "with_subtitles": _flag(with_subtitles),
    }
    if target_seconds not in (None, ""):
        data["target_seconds"] = _number(target_seconds, "the length", 0, 10000)
    for key, value in (("language", language), ("aspect_ratio", aspect_ratio), ("provider_tier", provider_tier)):
        if value:
            data[key] = value
    try:
        request = VideoRequest(**data)
    except ValidationError as exc:
        frappe.throw(_plain_validation(exc), frappe.ValidationError)
    if request.campaign:
        media_api._clean_name(request.campaign, "a campaign")
    return request


_OPTION_KEYS = ("voice", "lexicon", "overlays", "logo_position", "platform")
MAX_OPTIONS_CHARS = 8000
DURATIONS = (10, 15, 20, 30)
_TEXT_POSITIONS = ("top", "center", "bottom")
_LOGO_POSITIONS = ("none", "top_left", "top_right", "bottom_left", "bottom_right")
_FALLBACK_PLATFORMS = (("reels", "Instagram Reels", "9:16", 90), ("tiktok", "TikTok", "9:16", 180),
                       ("shorts", "YouTube Shorts", "9:16", 60), ("square", "Square post", "1:1", 60),
                       ("landscape", "Wide video (YouTube, website)", "16:9", 600))


def _options(value: Any) -> dict:
    """The optional extras as a plain dict with only known keys. The service validates the values."""
    if value in (None, "", "{}"):
        return {}
    if isinstance(value, str):
        if len(value) > MAX_OPTIONS_CHARS:
            frappe.throw(_("Please shorten the video options."), frappe.ValidationError)
        try:
            value = json.loads(value)
        except ValueError:
            frappe.throw(_("Please check the video options."), frappe.ValidationError)
    if not isinstance(value, dict):
        frappe.throw(_("Please check the video options."), frappe.ValidationError)
    return {k: value[k] for k in _OPTION_KEYS if value.get(k) not in (None, "", [], {})}


def _storyboard(value: Any) -> Storyboard | None:
    """The edited storyboard sent back by the page (a JSON text or a dict). Re-validated here and again by the service."""
    if value in (None, "", "null"):
        return None
    if isinstance(value, str):
        if len(value) > 60000:
            frappe.throw(_("The plan is too long."), frappe.ValidationError)
        try:
            value = json.loads(value)
        except ValueError:
            frappe.throw(_("The plan could not be read. Reload the page and try again."), frappe.ValidationError)
    if not isinstance(value, dict):
        frappe.throw(_("The plan could not be read. Reload the page and try again."), frappe.ValidationError)
    scenes = value.get("scenes")
    if isinstance(scenes, list) and len(scenes) > MAX_SCENES:
        frappe.throw(_("Use at most {0} scenes.").format(MAX_SCENES), frappe.ValidationError)
    try:
        return Storyboard(**value)
    except ValidationError as exc:
        frappe.throw(_plain_validation(exc), frappe.ValidationError)


_JOB_KEEP = ("name", "job_id", "status", "campaign", "brief", "estimated_cost", "actual_cost", "progress", "message",
             "approval_required", "assets", "scenes", "total_seconds", "language", "aspect_ratio", "asset",
             "created_at", "modified_at")
_SCENE_KEEP = ("no", "status", "message", "seconds", "cost", "attempts")


def _job_view(job: dict) -> dict:
    """A job as the page shows it: known plain fields only. Scenes keep their status, never provider details."""
    out = {k: job[k] for k in _JOB_KEEP if k in job and k != "scenes"}
    if isinstance(out.get("message"), str):
        out["message"] = out["message"][:300]
    scenes = []
    for scene in job.get("scenes") or []:
        if isinstance(scene, dict):
            row = {k: scene[k] for k in _SCENE_KEEP if k in scene}
            if isinstance(row.get("message"), str):
                row["message"] = row["message"][:200]
            scenes.append(row)
    if "scenes" in job:
        out["scenes"] = scenes
    return out


def _ref_view(ref) -> dict:
    return ref.model_dump(mode="json")


def _job_id(value: Any) -> str:
    return media_api._clean_name(value, "a video")


# --------------------------------------------------------------------------- endpoints


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=3600)
def create_storyboard(brief: str, language: str = "English", aspect_ratio: str = "9:16", target_seconds: float = 15,
                      with_voiceover=1, with_subtitles=1, campaign: str | None = None, reference_asset_ids=None,
                      provider_tier: str = "standard", budget_limit: float | None = None,
                      idempotency_key: str | None = None, options=None) -> dict:
    """Write the storyboard. Nothing is paid for yet. Returns {job_id, status, estimated_cost, trace_id}.

    ``options`` (optional, JSON text or a dict): ``voice``, ``lexicon`` (word -> how to say it), ``overlays``
    (``[{text, position, scene}]``), ``logo_position`` and ``platform``. The service checks every value again.
    """
    _require_user()
    company, user = _company(), _user()
    request = _request(brief, language, aspect_ratio, target_seconds, with_voiceover, with_subtitles, campaign,
                       reference_asset_ids, provider_tier, budget_limit, idempotency_key)
    extra = _options(options)
    service = default_video_service()
    if extra:
        return _ref_view(_call(service.create_storyboard, company, user, request, options=extra))
    return _ref_view(_call(service.create_storyboard, company, user, request))


@frappe.whitelist(methods=["GET"])
def get_storyboard(job_id: str) -> dict:
    _require_user()
    board = _call(default_video_service().get_storyboard, _company(), _user(), _job_id(job_id))
    data = board.model_dump(mode="json")
    data["total_seconds"] = round(sum(s["seconds"] for s in data["scenes"]), 2)
    return data


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=40, seconds=3600)
def approve_storyboard(job_id: str, storyboard=None) -> dict:
    """Approve the plan (optionally with edits). This releases the scene spend, so only admins and managers may."""
    _require_manager()
    job_id = _job_id(job_id)
    edited = _storyboard(storyboard)
    return _ref_view(_call(default_video_service().approve_storyboard, _company(), _user(), job_id, edited))


@frappe.whitelist(methods=["GET"])
def get_job(job_id: str) -> dict:
    _require_user()
    return _job_view(_call(default_video_service().get_job, _company(), _user(), _job_id(job_id)))


@frappe.whitelist(methods=["POST"])
def cancel_job(job_id: str) -> dict:
    _require_user()
    return _ref_view(_call(default_video_service().cancel_job, _company(), _user(), _job_id(job_id)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def retry_scene(job_id: str, scene_no: int) -> dict:
    """Try one failed scene again. It can cost money, so it needs the same role as approving the plan."""
    _require_manager()
    job_id = _job_id(job_id)
    try:
        number = int(scene_no)
    except (TypeError, ValueError):
        number = 0
    if number < 1 or number > MAX_SCENES:
        frappe.throw(_("Choose which scene to try again."), frappe.ValidationError)
    return _ref_view(_call(default_video_service().retry_scene, _company(), _user(), job_id, number))


@frappe.whitelist(methods=["GET"])
def list_videos(approval_status: str | None = None, campaign: str | None = None, limit: int = 30) -> list[dict]:
    """Videos as Media assets. The Media service cannot filter by type, so videos are picked out here."""
    _require_user()
    campaign = media_api._clean_name(campaign, "a campaign") if campaign else None
    if approval_status and approval_status not in media_api.APPROVAL_STATUSES:
        frappe.throw(_("Choose a status from the list."), frappe.ValidationError)
    try:
        size = max(1, min(int(limit), MAX_LIST))
    except (TypeError, ValueError):
        size = 30
    # Ask for a wide page, because other kinds of media share the list, then keep the first `size` videos.
    rows = _call(media_api.default_media_service().list_assets, _company(), _user(), campaign=campaign,
                 approval_status=approval_status, limit=MAX_LIST)
    videos = [r for r in rows if _asset_type(r) == "video"]
    return [media_api._view(a) for a in videos][:size]


def _asset_type(asset) -> str:
    return str(getattr(asset, "asset_type", None) or (asset.get("asset_type") if isinstance(asset, dict) else ""))


def _parse_range(header: str | None, size: int | None) -> tuple[int, int | None] | None:
    """A single 'bytes=a-b' range as (start, end or None). Anything else is ignored (the whole file is sent)."""
    match = _RANGE.match((header or "").strip())
    if not match or (not match.group(1) and not match.group(2)):
        return None
    if not match.group(1):  # suffix range needs the size
        if size is None:
            return None
        count = int(match.group(2))
        return (max(0, size - count), size - 1) if count else None
    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else None
    if end is not None and end < start:
        return None
    return start, end


def _slice(chunks, start: int, end: int | None):
    """Yield bytes start..end (inclusive) from an iterator of byte chunks."""
    pos = 0
    for chunk in chunks:
        nxt = pos + len(chunk)
        if nxt > start:
            lo = max(0, start - pos)
            hi = len(chunk) if end is None else min(len(chunk), end + 1 - pos)
            if hi > lo:
                yield chunk[lo:hi]
        pos = nxt
        if end is not None and pos > end:
            return


@frappe.whitelist(methods=["GET"])
def video_file(asset: str, download: int = 0, revision: int | None = None):
    """The video itself, streamed from the customer's Drive. Only the type, a safe file name and range headers are sent."""
    from werkzeug.wrappers import Response

    _require_user()
    asset = media_api._clean_name(asset, "a video")
    company, user = _company(), _user()
    service = media_api.default_media_service()
    view = _call(service.get_asset, company, user, asset)  # permission and Company checked first
    if _asset_type(view) != "video":
        frappe.throw(_("That is not a video."), frappe.ValidationError)
    number = media_api._revision_number(revision) if revision not in (None, "", 0, "0") else None
    opened = _call(service.open_asset, company, user, asset, number) if number else \
        _call(service.open_asset, company, user, asset)
    mime = "video/mp4" if view.mime_type == "video/mp4" else "application/octet-stream"
    attach = str(download) in ("1", "true", "True") or mime == "application/octet-stream"
    size = getattr(opened, "size", None)
    size = size if isinstance(size, int) else None
    chunks = media_api._chunks(opened)
    wanted = _parse_range(getattr(getattr(frappe, "request", None), "headers", {}).get("Range")
                          if getattr(frappe, "request", None) is not None else None, size)
    status = 200
    headers = {}
    if wanted and not attach:
        start, end = wanted
        if size is not None and start >= size:
            response = Response(b"", status=416)
            response.headers["Content-Range"] = f"bytes */{size}"
            return response
        if size is not None:
            end = size - 1 if end is None else min(end, size - 1)
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            headers["Content-Length"] = str(end - start + 1)
        else:
            headers["Content-Range"] = f"bytes {start}-{end if end is not None else ''}/*"
        chunks = _slice(chunks, start, end)
        status = 206
    elif size is not None and not attach:
        headers["Content-Length"] = str(size)
    response = Response(chunks, status=status, mimetype=mime, direct_passthrough=True)
    response.headers["Content-Disposition"] = \
        f'{"attachment" if attach else "inline"}; filename="{media_api._safe_filename(view.filename)}"'
    response.headers["Accept-Ranges"] = "bytes"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    for key, value in headers.items():
        response.headers[key] = value
    return response


@frappe.whitelist(methods=["GET"])
def get_video_options(language: str = "English") -> dict:
    """What the Make a video form may offer: lengths, where it will be shown, text and logo places, and voices."""
    _require_user()
    if language not in ("English", "Bangla"):
        frappe.throw(_("Choose the language from the list."), frappe.ValidationError)
    try:
        from reckon_sales_agent.media.video import presets

        platforms = [{"key": p.key, "label": p.label, "shape": p.aspect_ratio, "max_seconds": p.max_seconds}
                     for p in presets.PLATFORMS.values()]
        durations = list(presets.DURATION_PRESETS)
    except ImportError:
        platforms = [{"key": k, "label": label, "shape": shape, "max_seconds": sec}
                     for k, label, shape, sec in _FALLBACK_PLATFORMS]
        durations = list(DURATIONS)
    voices: list[str] = []
    method = getattr(default_video_service(), "list_voices", None)
    if method is not None:
        voices = [str(v)[:80] for v in (_call(method, _company(), _user(), language) or [])][:40]
    return {"durations": durations, "platforms": platforms, "text_positions": list(_TEXT_POSITIONS),
            "logo_positions": list(_LOGO_POSITIONS), "voices": voices}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=3600)
def make_platform_version(asset: str, revision: int, platform: str, mode: str = "pad") -> dict:
    """A resized version of an approved video for one place (for example Reels). It is a new version that waits for approval."""
    _require_user()
    asset = media_api._clean_name(asset, "a video")
    if not re.match(r"^[a-z_]{2,30}$", str(platform or "")):
        frappe.throw(_("Choose where the video will be shown."), frappe.ValidationError)
    try:
        number = int(revision)
    except (TypeError, ValueError):
        number = 0
    if number < 1:
        frappe.throw(_("Choose which version you are deciding on."), frappe.ValidationError)
    method = getattr(default_video_service(), "queue_platform_version", None)
    if method is None:
        frappe.throw(_("Other sizes are not available yet."), frappe.ValidationError)
    result = _call(method, _company(), _user(), asset, number, platform, mode)
    return {k: result[k] for k in ("job_id", "status", "asset", "revision", "message") if isinstance(result, dict) and k in result}
