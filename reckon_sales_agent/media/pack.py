"""Campaign pack and carousel export (pure; blueprint 7.1 Carousel Studio: export each slide, complete campaign pack).

A pack is a manifest: it groups what already exists (slides of one carousel, size variations of one picture, single
pictures) and says what is approved and what still needs a person. It copies nothing: every entry points at the
Drive file ID, which stays the canonical reference. Nothing here touches Drive or the database.
"""

from __future__ import annotations

from reckon_sales_agent.contracts.media import MediaAssetView
from reckon_sales_agent.media.quality import EXTENSIONS


def slide_export_name(campaign: str, slide: int, mime: str) -> str:
    """The name a slide is offered under when downloaded: ``<campaign>-slide-03.png``. Display only."""
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in (campaign or "carousel")).strip("-") or "carousel"
    return f"{safe[:60]}-slide-{int(slide):02d}.{EXTENSIONS.get(mime, 'png')}"


def _entry(view: MediaAssetView) -> dict:
    extra = view.extra or {}
    return {"asset": view.name, "revision": view.revision, "approval_status": view.approval_status,
            "drive_file_id": view.drive_file_id, "filename": view.filename, "mime_type": view.mime_type,
            "saved_in_drive": bool(view.drive_file_id), "human_review_required": bool(extra.get("human_review_required")),
            "label": extra.get("variant_label") or ""}


def build_pack_manifest(campaign: str, views: list[MediaAssetView]) -> dict:
    """Group a campaign's assets: carousels (by their slide group), size variations (by their source), single pictures."""
    carousels: dict[str, list[MediaAssetView]] = {}
    variations: dict[str, list[MediaAssetView]] = {}
    singles: list[MediaAssetView] = []
    sources: dict[str, MediaAssetView] = {v.name: v for v in views}
    for view in views:
        extra = view.extra or {}
        if extra.get("group"):
            carousels.setdefault(extra["group"], []).append(view)
        elif extra.get("origin") == "derived" and extra.get("source_asset"):
            variations.setdefault(extra["source_asset"], []).append(view)
        elif extra.get("origin") != "uploaded":
            singles.append(view)
    groups = []
    for group, slides in sorted(carousels.items()):
        ordered = sorted(slides, key=lambda v: (v.extra or {}).get("slide") or 0)
        groups.append({"kind": "carousel", "group": group, "items": [
            {**_entry(v), "slide": (v.extra or {}).get("slide"),
             "export_name": slide_export_name(campaign, (v.extra or {}).get("slide") or 0, v.mime_type)} for v in ordered]})
    for source, items in sorted(variations.items()):
        original = sources.get(source)
        groups.append({"kind": "size_variations", "source_asset": source,
                       "items": ([_entry(original)] if original else []) + [_entry(v) for v in items]})
    in_variations = {s for s in variations}
    for view in singles:
        if view.name not in in_variations:
            groups.append({"kind": "image", "items": [_entry(view)]})
    flat = [item for g in groups for item in g["items"]]
    approved = [i for i in flat if i["approval_status"] == "approved" and i["saved_in_drive"]]
    return {"campaign": campaign, "groups": groups,
            "totals": {"assets": len(flat), "approved": len(approved),
                       "waiting": sum(1 for i in flat if i["approval_status"] in ("draft", "pending_approval")),
                       "needs_human_review": sum(1 for i in flat if i["human_review_required"] and i["approval_status"] != "approved")},
            "ready": bool(flat) and len(approved) == len(flat)}
