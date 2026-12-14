"""Status machine, approval fingerprint and permission helpers. Pure: no Frappe.

Approval is a permission boundary: a person approves the EXACT revision (a fingerprint over the Company, the revision and
every channel's account, text, hashtags, link, title, summary, alt text and picture versions). The time of a post is not
part of it, so moving an approved post to another day keeps the approval while any change to the content clears it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed

ITEM_STATUSES = ("Draft", "Pending Approval", "Approved", "Scheduled", "Publishing", "Published", "Partly Published",
                 "Failed", "Cancelled")
VARIANT_STATUSES = ("Draft", "Pending Approval", "Approved", "Scheduled", "Publishing", "Published", "Failed", "Cancelled")
FINAL = frozenset({"Published", "Cancelled"})
EDITABLE = frozenset({"Draft", "Pending Approval", "Approved", "Scheduled", "Failed"})
ITEM_TRANSITIONS: dict[str, frozenset[str]] = {
    "Draft": frozenset({"Pending Approval", "Approved", "Cancelled"}),
    "Pending Approval": frozenset({"Draft", "Approved", "Cancelled"}),
    "Approved": frozenset({"Draft", "Scheduled", "Publishing", "Failed", "Published", "Partly Published", "Cancelled"}),
    "Scheduled": frozenset({"Draft", "Approved", "Publishing", "Published", "Partly Published", "Failed", "Cancelled"}),
    "Publishing": frozenset({"Scheduled", "Published", "Partly Published", "Failed"}),
    "Failed": frozenset({"Draft", "Scheduled", "Publishing", "Published", "Partly Published", "Cancelled"}),
    "Partly Published": frozenset({"Scheduled", "Publishing", "Published", "Failed", "Cancelled"}),
    "Published": frozenset(),
    "Cancelled": frozenset(),
}
LANGUAGES = ("English", "Bangla")
IDEA_STATUSES = ("New", "Saved", "Used", "Dismissed")
IDEA_SOURCES = ("ai", "manual", "seasonal", "plan")
TEMPLATE_KINDS = ("caption", "post", "week")

NOT_FOUND = "That post cannot be found."


class ContentError(ValidationFailed):
    """A plain-language refusal with a stable ``code`` for the UI."""

    def __init__(self, message: str, code: str, detail: str = ""):
        super().__init__(message, detail or code, code=code)


def can_move_item(current: str, new: str) -> bool:
    return current == new or new in ITEM_TRANSITIONS.get(current, frozenset())


def not_found(what: str = NOT_FOUND, detail: str = "") -> PermissionDenied:
    return PermissionDenied(what, detail or "not found in company", code="content_not_found")


def denied(message: str = "You do not have permission to do this.", detail: str = "") -> PermissionDenied:
    return PermissionDenied(message, detail or "permission", code="content_permission")


# --------------------------------------------------------------------------- fingerprint


def _variant_part(v: dict, with_channel_order: bool = True) -> list:
    return [v.get("channel") or "", v.get("account") or "", (v.get("caption") or "").strip(),
            list(v.get("hashtags") or []), (v.get("link") or "").strip(), (v.get("title") or "").strip(),
            (v.get("summary") or "").strip(), (v.get("alt_text") or "").strip(),
            [[m.get("asset") or "", int(m.get("revision") or 0)] for m in (v.get("media") or [])]]


def _digest(parts: list) -> str:
    body = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def content_hash(variants: Sequence[dict]) -> str:
    """The content without Company or revision: equal hashes mean an edit changed nothing that was approved."""
    return _digest(sorted((_variant_part(v) for v in variants), key=lambda p: p[0]))


def fingerprint(company: str, revision: int, variants: Sequence[dict]) -> str:
    """What the approver agreed to. See contracts.md section 3."""
    return _digest([company, int(revision), sorted((_variant_part(v) for v in variants), key=lambda p: p[0])])


def approval_current(item: dict, variants: Sequence[dict]) -> bool:
    """True while the stored approval still covers the content as it is now."""
    return bool(item.get("fingerprint")) and int(item.get("approved_revision") or 0) == int(item.get("revision") or 0) \
        and item["fingerprint"] == fingerprint(item["company"], int(item["revision"]), variants)


# --------------------------------------------------------------------------- status


def publication_to_variant_status(status: str) -> str:
    """Media Publication / social post status -> variant status."""
    return {"draft": "Approved", "pending_approval": "Pending Approval", "approved": "Publishing", "scheduled": "Scheduled",
            "publishing": "Publishing", "published": "Published", "failed": "Failed", "cancelled": "Cancelled"}.get(
        (status or "").lower(), "Failed")


def derive_item_status(current: str, variant_statuses: Sequence[str]) -> str:
    """The item's status after its variants moved (publishing records changed or a person marked one posted)."""
    if current in ("Draft", "Pending Approval", "Cancelled") or not variant_statuses:
        return current
    live = [s for s in variant_statuses if s != "Cancelled"]
    if not live:
        return "Cancelled"
    if "Publishing" in live:
        return "Publishing"
    if all(s == "Published" for s in live):
        return "Published"
    if "Scheduled" in live or "Approved" in live:
        return "Scheduled" if "Scheduled" in live else "Approved"
    # every live variant is Published or Failed (or still a draft/pending)
    if "Published" in live and "Failed" in live:
        return "Partly Published"
    if "Failed" in live:
        return "Failed"
    return current


def actions_for(item: dict, variants: Sequence[dict], *, is_manager: bool, is_owner: bool, is_writer: bool = True) -> list[str]:
    """Buttons this person may use now. The UI shows only these."""
    status = item["status"]
    out: list[str] = []
    if not is_writer or status in FINAL:
        return ["duplicate"] if is_writer else []
    if status in EDITABLE:
        out.append("edit")
    if status == "Draft":
        out.append("submit")
    if is_manager:
        if status in ("Draft", "Pending Approval"):
            out.append("approve")
        if status == "Pending Approval":
            out.append("reject")
        if status in ("Approved", "Failed", "Partly Published") and approval_current(item, variants):
            out += ["schedule", "publish_now"]
        if status in ("Approved", "Scheduled", "Failed", "Partly Published"):
            out.append("reschedule")
        if status != "Publishing":
            out.append("cancel")
        if any(v.get("manual") and v["status"] in ("Scheduled", "Approved") for v in variants):
            out.append("mark_posted")
    else:
        if status in ("Draft", "Pending Approval"):
            out.append("reschedule")
        if status == "Draft" and is_owner:
            out.append("cancel")
    out.append("duplicate")
    return out


def guard(checks, company: str, user: str, action: str) -> None:
    """Company active, subscription active and the person allowed (``create``/``view`` or ``approve``)."""
    if not company or not user:
        raise PermissionDenied("Choose a company first.", "company or user missing", code="content_permission")
    if not checks.company_active(company):
        raise PermissionDenied("This company is not active.", "company inactive", code="content_permission")
    if not checks.entitled(company):
        raise PermissionDenied("The Sales Agent subscription is not active.", "not entitled", code="content_permission")
    if not checks.user_can(company, user, action):
        raise denied(detail=f"{user} cannot {action}")
