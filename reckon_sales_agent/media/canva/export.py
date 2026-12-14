"""Bring back from Canva (RSA-804): explicit export, verified download, NEW Media Asset Revision in Drive.

Flow: start export -> poll (bounded; if Canva is still working the request returns "in progress" and a worker finishes)
-> download (https, Canva host, size capped) -> file type by content, never by name -> temporary workspace -> Drive upload
through ``run_drive_stages`` -> ``commit_metadata`` creates the next revision (pending approval, Canva design recorded).
The original revision is never touched. The temporary file is deleted on every outcome. The worker re-checks Company,
permission and the connection before doing anything.
"""

from __future__ import annotations

import hashlib

from reckon_sales_agent.contracts.errors import SalesAgentError, ValidationFailed
from reckon_sales_agent.media.canva.deps import DEFAULT_CAMPAIGN, CanvaDeps
from reckon_sales_agent.media.quality import check_image
from reckon_sales_agent.providers.canva import CanvaNotFound, CanvaRateLimited
from reckon_sales_agent.storage import schema as s
from reckon_sales_agent.storage.pipeline import advance, run_drive_stages
from reckon_sales_agent.storage.schema import PURPOSE_CANVA, JobSnapshot

EXPECTED = {"png": ("image/png", "png"), "jpg": ("image/jpeg", "jpg"), "mp4": ("video/mp4", "mp4")}
GENERIC = "Something went wrong while bringing the design back from Canva. Please try again."
DRIVE_FAILED = ("Saving the Canva file to Google Drive did not finish. Choose Bring back from Canva again; "
                "your original picture was not changed.")
MIN_SIDE = 64
WORKER_WAIT_SECONDS = 240.0
POLL_INTERVAL = 1.5        # first wait; Canva documents no fixed interval, only "exponential backoff"
POLL_MAX_INTERVAL = 10.0   # export polling is limited to 120 per minute per user


class ExportService:
    def __init__(self, deps: CanvaDeps):
        self.d = deps

    # -- request side --------------------------------------------------------------------------------------
    def bring_back(self, company: str, user: str, design: str, fmt: str = "png") -> dict:
        d = self.d
        d.guard(company, user, "create")
        row = d.design(company, design)
        asset = d.asset(company, row["source_asset"])
        allowed = ("mp4",) if asset.get("asset_type") == "video" else ("png", "jpg")
        if fmt not in allowed:
            raise ValidationFailed("That file type is not available for this item.", f"format {fmt!r}",
                                   code="canva_format_not_allowed")
        if row["status"] == "exporting" and row.get("last_export_job") and row.get("export_format") == fmt:
            job = row["last_export_job"]                                    # already running: do not start a second
        else:
            token = d.credentials.access_token(company)
            try:
                job = d.client.start_export(token, row["canva_design_id"], fmt)
            except CanvaNotFound:
                d.designs.update(design, status="expired", last_error="The design was removed in Canva.")
                d.media.commit()
                raise ValidationFailed("This design no longer exists in Canva.", "design not found",
                                       code="canva_design_expired") from None
            d.designs.update(design, status="exporting", last_export_job=job, export_format=fmt, last_error="",
                             export_requested_by=user, export_started_at=d.clock())
            d.media.commit()
        out = self._advance(design, wait=d.poll_seconds)
        if out["status"] == "in_progress":
            d.enqueue(design, "export")                                     # runs after commit; worker re-validates
        return out

    # -- worker side ---------------------------------------------------------------------------------------
    def complete_export(self, design: str) -> dict:
        """RQ worker: finish a running export. Idempotent; a duplicate or late run does nothing."""
        d = self.d
        row = d.designs.get(design)
        if not row or row["status"] != "exporting" or not row.get("last_export_job"):
            return {"status": "skipped"}
        company, user = row["company"], row.get("export_requested_by") or ""
        try:
            d.guard(company, user, "create")
            d.credentials.access_token(company)
        except SalesAgentError as exc:
            return self._fail(design, exc.message_for_user)
        return self._advance(design, wait=WORKER_WAIT_SECONDS)

    def sweep(self) -> dict:
        """Scheduler: exports whose worker died are queued again; exports older than Canva keeps results are failed."""
        d, out = self.d, {"requeued": 0, "failed": 0}
        for row in d.designs.stale_exporting(d.clock() - 300):
            started = float(row.get("export_started_at") or 0)
            if started and d.clock() - started > d.export_valid_seconds:
                self._fail(row["name"], "The export took too long and Canva no longer holds it. Please try again.")
                out["failed"] += 1
            else:
                d.enqueue(row["name"], "export")
                out["requeued"] += 1
        return out

    # -- shared --------------------------------------------------------------------------------------------
    def _fail(self, design: str, message: str) -> dict:
        self.d.designs.update(design, status="failed", last_error=message[:300])
        self.d.media.commit()
        return {"status": "failed", "design": design, "message": message}

    def _advance(self, design: str, wait: float) -> dict:
        d = self.d
        row = d.designs.get(design)
        job = row["last_export_job"]
        deadline, delay = d.clock() + wait, POLL_INTERVAL
        while True:
            try:
                token = d.credentials.access_token(row["company"])
                state = d.client.get_export(token, job)
            except CanvaRateLimited:
                return {"status": "in_progress", "design": design, "job": job}
            except CanvaNotFound:
                return self._fail(design, "Canva no longer holds this export. Please try again.")
            except SalesAgentError as exc:
                return self._fail(design, exc.message_for_user)
            if state["status"] == "success":
                return self._import(design, row, state["urls"][0])
            if state["status"] == "failed":
                return self._fail(design, state["message"])
            if d.clock() >= deadline:
                return {"status": "in_progress", "design": design, "job": job}
            d.sleep(delay)
            delay = min(delay * 1.5, POLL_MAX_INTERVAL)

    def _import(self, design: str, row: dict, url: str) -> dict:
        d = self.d
        company, fmt = row["company"], row.get("export_format") or "png"
        user = row.get("export_requested_by") or row.get("created_by") or ""
        proc = ""
        try:
            data, _declared = d.client.download(url)
            facts, notes, quality = self._verify(data, fmt)
            asset = d.asset(company, row["source_asset"])
            campaign = asset.get("campaign") or DEFAULT_CAMPAIGN
            folder = d.storage.ensure_folder(company, PURPOSE_CANVA, campaign)
            sha = hashlib.sha256(data).hexdigest()
            mime, ext = EXPECTED[fmt]
            filename = f"canva-{sha[:16]}.{ext}"
            proc = d.media.create_processing_job(company, f"canva:{design}:{row['last_export_job']}")
            d.workspaces.write(proc, filename, [data])
            d.media.set_processing_fields(proc, temp_file=filename, mime_type=mime, expected_sha256=sha,
                                          output_folder_id=folder.folder_id)
            store = d.media.processing_store()
            snap = store.load(proc)
            snap.idempotency_key = snap.idempotency_key or f"canva:{design}:{row['last_export_job']}"
            for step in (s.GENERATING, s.TEMPORARY_OUTPUT, s.QUALITY_CHECK):
                advance(store, snap, step)
            new_revision: list[int] = []
            exported_file: list[str] = []

            def commit_metadata(job: JobSnapshot) -> None:
                exported_file[:] = [job.output_drive_file_id or ""]
                new_revision.append(self._commit_revision(company, user, row, design, job, facts, mime, len(data),
                                                          quality, notes))

            result = run_drive_stages(proc, company, store, d.storage, d.workspaces, commit_metadata)
            if result.status != s.COMPLETED or not new_revision:
                return self._fail(design, DRIVE_FAILED)
            d.designs.update(design, status="exported", exported_revision=new_revision[0], last_error="",
                             exported_drive_file_id=exported_file[0] if exported_file else "")
            d.media.commit()
            return {"status": "exported", "design": design, "asset": row["source_asset"], "revision": new_revision[0],
                    "approval_status": "draft" if quality == "failed" else "pending_approval",
                    "quality_status": quality, "quality_notes": notes,
                    "message": "The design was saved as a new version. It needs approval before it can be used."}
        except SalesAgentError as exc:
            return self._fail(design, exc.message_for_user)
        except Exception:  # noqa: BLE001 - detail may hold a signed URL, so none is kept
            return self._fail(design, GENERIC)
        finally:
            if proc:
                try:
                    d.workspaces.release(proc)
                except Exception:  # noqa: BLE001 - the hourly sweep removes leftovers
                    pass

    def _verify(self, data: bytes, fmt: str):
        """Type by content, size by length. Returns (facts or None, notes, quality_status)."""
        cap = self.d.settings.max_download_bytes
        if not data or len(data) > cap:
            raise ValidationFailed("The file from Canva is empty or too large.", "size check", code="canva_bad_file")
        expected, _ext = EXPECTED[fmt]
        if fmt == "mp4":
            if len(data) < 12 or data[4:8] != b"ftyp":
                raise ValidationFailed("Canva sent a file that is not a video.", "mp4 magic mismatch", code="canva_bad_file")
            return None, ["The video was not checked automatically. Please watch it before approving."], "needs_attention"
        facts, report = check_image(data, "", frozenset(), [], False, MIN_SIDE)
        if facts is None or facts.mime != expected:
            raise ValidationFailed("Canva sent a file that is not the picture type we asked for.", "image magic mismatch",
                                   code="canva_bad_file")
        notes = report.notes()
        status = "failed" if not report.passed else "needs_attention" if notes else "passed"
        return facts, notes, status

    def _commit_revision(self, company, user, row, design, job: JobSnapshot, facts, mime, size, quality, notes) -> int:
        """Idempotent (the pipeline may run it again after a crash): one revision per Drive file."""
        m = self.d.media
        for existing in m.revisions(row["source_asset"]):
            if existing.get("drive_file_id") == job.output_drive_file_id:
                return int(existing["revision"])
        number = m.next_revision(row["source_asset"])
        m.create_revision({
            "company": company, "asset": row["source_asset"], "revision": number,
            "approval_status": "draft" if quality == "failed" else "pending_approval",
            "drive_file_id": job.output_drive_file_id, "checksum_sha256": job.expected_sha256, "mime_type": mime,
            "size_bytes": size, "width": facts.width if facts else 0, "height": facts.height if facts else 0,
            "quality_status": quality, "quality_notes": "\n".join(notes), "generation_job": "",
            "provider": "canva", "model": "", "skill_pins": "", "created_by_user": user, "canva_design": design})
        m.update_asset(row["source_asset"], current_revision=number)
        return number

