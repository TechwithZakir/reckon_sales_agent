"""Approval Inbox API (RSA-510) and the 'Publish' flow for Media Studio (design 15.5).

One place where a person sees everything waiting for them: pictures, videos, Canva returns, agent runs and posts.
It does not decide anything itself. Deciding goes through the owners' own endpoints:

* pictures, videos and Canva returns: ``api_v1_media.decide_approval`` (the page calls it directly);
* agent runs: ``api_v1_agents.resume_execution`` (stream S1), reached through ``decide_run`` below so the page never
  handles the safety fingerprint;
* posts: the publishing API (stream S4), reached through ``publish_asset`` / ``decide_publication`` below.

The other streams' modules are looked up by name at call time. A missing module or method is reported as "not
available yet" and never breaks the inbox. The Company always comes from the server session; managers decide, others
only see their own requests where the owning service allows it.
"""

from __future__ import annotations

import importlib
from datetime import datetime
from typing import Any

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent import api_v1_media as media_api
from reckon_sales_agent.contracts import SalesAgentError

MAX_LIST = 50
MAX_COMMENT = 1000
MAX_CAPTION = 5000
CHANNELS = ("Facebook Page", "LinkedIn", "Instagram")
# Names the owning streams document; the first one found is used.
_NAMES = {
    "list_runs": ("list_executions", "list_runs"),
    "get_run": ("get_execution",),
    "resume_run": ("resume_execution",),
    "cancel_run": ("cancel_execution",),
    "create": ("create_publication", "create"),
    "submit": ("submit_publication", "submit"),
    "now": ("publish_now", "publish_publication", "publish"),
    "schedule": ("schedule_publication", "schedule"),
    "cancel": ("cancel_publication", "cancel"),
    "list": ("list_publications", "list"),
}


# --------------------------------------------------------------------------- seams (replaced in tests)


def _module(name: str):
    try:
        return importlib.import_module(f"reckon_sales_agent.{name}")
    except ImportError:
        return None


def _agents_api():
    return _module("api_v1_agents")


def _publish_api():
    return _module("api_v1_publish")


def _method(module, key: str):
    for name in _NAMES[key]:
        fn = getattr(module, name, None) if module else None
        if callable(fn):
            return fn
    return None


def _require_manager() -> None:
    media_api._require_manager()


def _company() -> str:
    return media_api._company()


def _plain(exc: SalesAgentError):
    frappe.throw(_(exc.message_for_user), frappe.ValidationError)


def _clean(value: Any, what: str) -> str:
    return media_api._clean_name(value, what)


def _comment(value: Any) -> str:
    text = (value or "").strip() if isinstance(value, str) or value is None else ""
    if len(text) > MAX_COMMENT:
        frappe.throw(_("Keep the comment under {0} characters.").format(MAX_COMMENT), frappe.ValidationError)
    return text


# --------------------------------------------------------------------------- the inbox


def _group(assets: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    pictures, videos, canva = [], [], []
    for a in assets:
        source = str((a.get("extra") or {}).get("source") or "")
        if a.get("asset_type") == "video":
            videos.append(a)
        elif source == "canva":
            canva.append(a)
        else:
            pictures.append(a)
    return pictures, videos, canva


def _run_view(row: dict) -> dict:
    keep = ("name", "objective", "status", "approval_action", "estimated_cost", "approval_expires", "campaign_id")
    return {k: row.get(k) for k in keep if k in row}


def _post_view(row: dict) -> dict:
    keep = ("name", "asset", "revision", "channel", "account", "status", "caption", "link_url", "scheduled_for",
            "requested_by", "error")
    return {k: row.get(k) for k in keep if k in row}


def _section(fn, *args, **kwargs) -> tuple[list[dict], bool]:
    """Run one source. ``(rows, available)``: a failing source empties its own section only."""
    if fn is None:
        return [], False
    try:
        rows = fn(*args, **kwargs)
    except Exception:  # noqa: BLE001 - one section failing must not hide the others
        return [], False
    if isinstance(rows, dict):  # the agents API answers {items, count, start}
        rows = rows.get("items") or []
    return list(rows or []), True


@frappe.whitelist(methods=["GET"])
def get_inbox(limit: int = MAX_LIST) -> dict:
    """Everything waiting for a person: ``{pictures, videos, canva, runs, posts, unavailable: [section names]}``."""
    _require_manager()
    _company()  # the Company comes from the session; the service re-checks it
    try:
        size = max(1, min(int(limit), MAX_LIST))
    except (TypeError, ValueError):
        size = MAX_LIST
    unavailable: list[str] = []
    assets, ok = _section(media_api.approval_inbox, size)
    if not ok:
        unavailable += ["pictures", "videos", "canva"]
    pictures, videos, canva = _group(assets)
    runs, ok = _section(_method(_agents_api(), "list_runs"), "waiting_approval", size) if _method(
        _agents_api(), "list_runs") else ([], False)
    if not ok:
        unavailable.append("runs")
    posts, ok = _section(_method(_publish_api(), "list"), "pending_approval", None) if _method(
        _publish_api(), "list") else ([], False)
    if not ok:
        unavailable.append("posts")
    return {"pictures": pictures, "videos": videos, "canva": canva, "runs": [_run_view(r) for r in runs][:size],
            "posts": [_post_view(p) for p in posts][:size], "unavailable": unavailable}


@frappe.whitelist(methods=["GET"])
def get_inbox_count() -> dict:
    """A small number for a badge: how many things wait. Managers only; anyone else gets zero."""
    _company()
    if not media_api._is_manager():
        return {"count": 0}
    data = get_inbox(MAX_LIST)
    return {"count": sum(len(data[k]) for k in ("pictures", "videos", "canva", "runs", "posts"))}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def decide_run(execution_id: str, decision: str, comment: str = "") -> dict:
    """Approve or stop an agent run that is paused for a person. The safety fingerprint is read here, on the server."""
    _require_manager()
    _company()
    if decision not in ("approve", "reject"):
        frappe.throw(_("Choose approve or reject."), frappe.ValidationError)
    execution_id = _clean(execution_id, "a run")
    comment = _comment(comment)
    if decision == "reject" and not comment:
        frappe.throw(_("Say briefly why you are rejecting it, so the next try can be better."), frappe.ValidationError)
    agents = _agents_api()
    getter, resumer = _method(agents, "get_run"), _method(agents, "resume_run")
    if not (getter and resumer):
        frappe.throw(_("This is not available yet."), frappe.ValidationError)
    try:
        run = getter(execution_id)
        fingerprint = (run or {}).get("approval_fingerprint") or ""
        if (run or {}).get("status") != "waiting_approval" or not fingerprint:
            frappe.throw(_("This is no longer waiting for you."), frappe.ValidationError)
        return _run_view(resumer(execution_id, decision, fingerprint) or {})
    except SalesAgentError as exc:
        _plain(exc)


# --------------------------------------------------------------------------- publishing (stream S4's API)


def _when(value: Any) -> float | None:
    """A date and time from the picker (``2026-12-20 09:30:00``) as a Unix time, in the server's timezone. None = now."""
    if value in (None, ""):
        return None
    try:
        from frappe.utils import get_datetime

        return get_datetime(value).timestamp()
    except Exception:  # noqa: BLE001
        pass
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except ValueError:
        frappe.throw(_("Choose a date and time in the future."), frappe.ValidationError)


def _stamp(value: Any) -> str:
    """The picker's date and time as the posting service wants it: ``YYYY-MM-DD HH:MM``."""
    return str(value).strip()[:16]


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def publish_asset(asset: str, revision: int, channel: str, caption: str, account: str = "", link_url: str = "",
                  alt_text: str = "", scheduled_for: str | None = None) -> dict:
    """Make a post from an APPROVED picture version.

    Anyone with a Sales Agent role can prepare a post: it then waits in the inbox for a manager. A manager who does
    this is the approver: the post is scheduled for ``scheduled_for`` or sent now. Only the exact text, channel and
    account approved here can go out; changing any of them needs a new approval.
    """
    media_api._require_user()
    _company()
    asset = _clean(asset, "a picture")
    if channel not in CHANNELS:
        frappe.throw(_("Choose where to post: Facebook Page, LinkedIn or Instagram."), frappe.ValidationError)
    caption = (caption or "").strip()
    if not caption or len(caption) > MAX_CAPTION:
        frappe.throw(_("Write the post text (up to {0} characters).").format(MAX_CAPTION), frappe.ValidationError)
    try:
        number = int(revision)
    except (TypeError, ValueError):
        number = 0
    if number < 1:
        frappe.throw(_("Choose which version you are posting."), frappe.ValidationError)
    api = _publish_api()
    create, submit = _method(api, "create"), _method(api, "submit")
    if not (create and submit):
        frappe.throw(_("Posting is not available yet."), frappe.ValidationError)
    when = _when(scheduled_for)
    try:
        row = create(asset, number, channel, caption, account=(account or "").strip(),
                     link_url=(link_url or "").strip(), alt_text=(alt_text or "").strip())
        name = row["name"]
        if not media_api._is_manager():
            return _post_view(submit(name) or row)
        step = _method(api, "schedule") if when else _method(api, "now")
        if step is None:
            return _post_view(submit(name) or row)
        return _post_view((step(name, _stamp(scheduled_for)) if when else step(name)) or row)
    except SalesAgentError as exc:
        _plain(exc)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def decide_publication(publication: str, decision: str, scheduled_for: str | None = None) -> dict:
    """A manager approves a waiting post (send now, or at a chosen time) or cancels it."""
    _require_manager()
    _company()
    publication = _clean(publication, "a post")
    if decision not in ("approve", "reject"):
        frappe.throw(_("Choose approve or reject."), frappe.ValidationError)
    api = _publish_api()
    when = _when(scheduled_for)
    fn = _method(api, "cancel") if decision == "reject" else (_method(api, "schedule") if when else _method(api, "now"))
    if fn is None:
        frappe.throw(_("Posting is not available yet."), frappe.ValidationError)
    try:
        row = fn(publication, _stamp(scheduled_for)) if (when and decision == "approve") else fn(publication)
        return _post_view(row or {})
    except SalesAgentError as exc:
        _plain(exc)


@frappe.whitelist(methods=["GET"])
def list_posts(status: str | None = None, asset: str | None = None, limit: int = 30) -> dict:
    """Posts made from pictures, for the 'Posts' list. ``available`` is False until the posting service is installed."""
    media_api._require_user()
    _company()
    fn = _method(_publish_api(), "list")
    if fn is None:
        return {"available": False, "posts": []}
    if asset:
        asset = _clean(asset, "a picture")
    try:
        size = max(1, min(int(limit), 100))
    except (TypeError, ValueError):
        size = 30
    try:
        return {"available": True, "posts": [_post_view(p) for p in (fn(status or None, asset) or [])[:size]]}
    except SalesAgentError as exc:
        _plain(exc)
