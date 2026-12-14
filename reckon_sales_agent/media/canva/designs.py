"""Edit in Canva (RSA-803): send an approved revision from Drive to the person's Canva as a new design.

Only an approved revision whose file is in the Company's own Drive may be sent. The file passes through the temporary
workspace (read from Drive, uploaded to Canva, deleted). Only the Canva design id is kept: the edit link expires after
30 days, so it is fetched again by id (``get_edit_link``) and never stored as truth.
"""

from __future__ import annotations

from reckon_sales_agent.contracts.canva import CanvaDesignView
from reckon_sales_agent.contracts.errors import (
    ApprovalRequired,
    PermissionDenied,
    SalesAgentError,
    ValidationFailed,
)
from reckon_sales_agent.media.canva.deps import IDEMPOTENCY_WINDOW, CanvaDeps
from reckon_sales_agent.providers.canva import MAX_UPLOAD_BYTES, CanvaNotFound

UPLOADABLE = {"image/png", "image/jpeg", "image/webp"}


class DesignService:
    def __init__(self, deps: CanvaDeps):
        self.d = deps

    def edit_in_canva(self, company: str, user: str, asset: str, revision: int) -> CanvaDesignView:
        d = self.d
        d.guard(company, user, "create")
        record = d.asset(company, asset)
        row = d.media.get_revision(asset, int(revision))
        if row is None or row["company"] != company:
            raise PermissionDenied("That picture cannot be found.", "revision missing")
        if row.get("approval_status") != "approved" or not row.get("drive_file_id"):
            raise ApprovalRequired("Approve this picture first. Only approved pictures that are saved in Google Drive "
                                   "can be sent to Canva.", "revision not approved or not in drive")
        mime = row.get("mime_type") or record.get("mime_type") or ""
        if record.get("asset_type") == "video" or mime not in UPLOADABLE:
            raise ValidationFailed("Only pictures can be sent to Canva for editing at the moment.", f"mime {mime!r}",
                                   code="canva_not_a_picture")
        existing = d.designs.find_recent(company, asset, int(revision), user, d.clock() - IDEMPOTENCY_WINDOW)
        if existing and existing["status"] in ("open", "exporting", "exported"):
            return self.get_edit_link(company, user, existing["name"])
        token = d.credentials.access_token(company)             # before touching Drive: not connected stops here
        d.storage.get_reference(company, row["drive_file_id"])  # tenant check on the Drive file
        data = self._read_from_drive(company, row)
        title = f"{(record.get('filename') or asset)[:200]} v{int(revision)}"
        asset_id = d.client.upload_asset(token, (record.get("filename") or asset), data, mime)
        design_id, edit_url = d.client.create_design(token, asset_id, title)
        name = d.designs.create({"company": company, "source_asset": asset, "source_revision": int(revision),
                                 "canva_design_id": design_id, "status": "open", "created_by": user,
                                 "campaign": record.get("campaign") or ""})
        d.media.commit()
        return d.view(d.designs.get(name), edit_url)

    def _read_from_drive(self, company: str, row: dict) -> bytes:
        d = self.d
        job = d.job_id()
        try:
            chunks = d.storage.open_stream(company, row["drive_file_id"])
            path = d.workspaces.write(job, "source.bin", _capped(chunks, MAX_UPLOAD_BYTES))
            return path.read_bytes()
        finally:
            try:
                d.workspaces.release(job)
            except Exception:  # noqa: BLE001 - the hourly sweep removes leftovers
                pass

    def get_edit_link(self, company: str, user: str, design: str) -> CanvaDesignView:
        d = self.d
        d.guard(company, user, "create")
        row = d.design(company, design)
        token = d.credentials.access_token(company)
        try:
            fresh = d.client.get_design(token, row["canva_design_id"])
        except CanvaNotFound:
            d.designs.update(row["name"], status="expired", last_error="The design was removed in Canva.")
            d.media.commit()
            raise ValidationFailed("This design no longer exists in Canva. Open the picture and choose Edit in Canva "
                                   "again.", "design not found at canva", code="canva_design_expired") from None
        if row["status"] == "expired":
            d.designs.update(row["name"], status="open", last_error="")
            row = d.designs.get(row["name"])
        return d.view(row, fresh["edit_url"])

    def list_designs(self, company: str, user: str, asset: str | None = None) -> list[CanvaDesignView]:
        d = self.d
        d.guard(company, user, "view")
        if asset:
            d.asset(company, asset)
        return [d.view(r) for r in d.designs.list(company, asset, 100) if r["company"] == company]


def _capped(chunks, cap: int):
    total = 0
    for chunk in chunks:
        total += len(chunk)
        if total > cap:
            raise ValidationFailed("This picture is too large to send to Canva (the limit is 50 MB).", "over cap",
                                   code="canva_file_too_big")
        yield chunk


__all__ = ["DesignService", "SalesAgentError"]
