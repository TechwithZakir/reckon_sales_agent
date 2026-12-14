"""The content library: approved media (by reference), saved captions, templates and hashtag sets. Pure: ports only.

Media is never copied: an entry names a Media Asset and version, and the picture itself is shown through the existing
``api_v1_media.asset_file`` endpoint that streams it from the Company's Google Drive.
"""

from __future__ import annotations

from reckon_sales_agent.content_studio import calendar as cal
from reckon_sales_agent.content_studio import workflow as wf
from reckon_sales_agent.content_studio.ports import Deps
from reckon_sales_agent.content_studio.templates import hashtag_entry, template_entry
from reckon_sales_agent.content_studio.workflow import ContentError, not_found

MEDIA_KINDS = ("image", "video", "carousel")
KINDS = ("all", "media", "caption", "template", "hashtag_set") + MEDIA_KINDS


class MediaRepoCatalog:
    """``MediaCatalog`` over the Media Studio repository port (Frappe or in-memory): approved versions only."""

    def __init__(self, media_repo):
        self.repo = media_repo

    def asset(self, company: str, asset: str) -> dict | None:
        row = self.repo.get_asset(asset) if asset else None
        return dict(row) if row and row.get("company") == company else None

    def revision(self, company: str, asset: str, revision: int) -> dict | None:
        if not self.asset(company, asset):
            return None
        rev = self.repo.get_revision(asset, int(revision))
        if rev is None or rev.get("company") != company:
            return None
        approval = self.repo.get_approval(asset, int(revision))
        approved = bool(rev.get("approval_status") == "approved" and rev.get("drive_file_id") and approval
                        and approval.get("decision") == "approve" and approval.get("company") in (company, None))
        return {"asset": asset, "revision": int(revision), "approved": approved, "mime_type": rev.get("mime_type") or "",
                "exists": True}

    def approved_assets(self, company: str, limit: int = 500) -> list[dict]:
        out = []
        for row in self.repo.list_assets(company, None, "approved", limit):
            rev = self.revision(company, row["name"], int(row.get("current_revision") or 1))
            if rev and rev["approved"]:
                out.append({**row, "approved_revision": rev["revision"]})
        return out


def media_entry(row: dict) -> dict:
    return {"kind": "media", "id": row["name"], "title": row.get("filename") or row["name"],
            "media": {"asset": row["name"], "revision": int(row.get("approved_revision") or row.get("current_revision") or 1),
                      "asset_type": row.get("asset_type") or "image", "mime_type": row.get("mime_type") or "",
                      "campaign": row.get("campaign") or "", "created": cal.iso(row.get("creation"))},
            "text": "", "channels": [], "language": "", "tags": [], "usage_count": 0}


def _match(q: str, *texts: str) -> bool:
    q = q.casefold()
    return not q or any(q in (t or "").casefold() for t in texts)


def library(deps: Deps, company: str, user: str, kind: str = "all", q: str = "", page: int = 1, page_size: int = 25) -> dict:
    wf.guard(deps.checks, company, user, "view")
    if kind not in KINDS:
        raise ContentError("Choose what to show from the list.", "content_template_invalid", "kind")
    q = (q or "").strip()[:100]
    page, size = max(1, int(page or 1)), max(1, min(int(page_size or 25), 100))
    entries: list[dict] = []
    if kind in ("all", "media") + MEDIA_KINDS:
        entries += [m for m in (media_entry(r) for r in deps.catalog.approved_assets(company)
                                if _match(q, r.get("filename", ""), r.get("campaign", "")))
                    if kind not in MEDIA_KINDS or (m.get("media") or {}).get("asset_type") == kind]
    if kind in ("all", "caption", "template"):
        rows, _ = deps.repo.find("template", company, {}, q, 0, 500, "modified desc")
        for r in rows:
            e = template_entry(r)
            if kind == "all" or e["kind"] == kind:
                entries.append(e)
    if kind in ("all", "hashtag_set"):
        rows, _ = deps.repo.find("hashtags", company, {}, q, 0, 500, "modified desc")
        entries += [hashtag_entry(r) for r in rows]
    total = len(entries)
    window = entries[(page - 1) * size: page * size]
    return {"items": window, "page": page, "page_size": size, "total": total, "has_more": page * size < total}


def apply_hashtag_set(deps: Deps, company: str, set_name: str) -> list[str]:
    """Hashtags of a saved set (counts a use). ``set_name`` is the record name."""
    row = deps.repo.get("hashtags", set_name)
    if not row or row["company"] != company:
        raise not_found("That hashtag set cannot be found.", f"hashtags {set_name} not in {company}")
    deps.repo.update("hashtags", set_name, usage_count=int(row.get("usage_count") or 0) + 1)
    deps.repo.commit()
    return list(row.get("tags") or [])
