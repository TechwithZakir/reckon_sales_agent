"""Drive upload stages of a media job, with persisted state and safe retry (contracts.md section 6, RSA-604/608).

QUALITY_CHECK -> DRIVE_UPLOAD -> DRIVE_VERIFICATION -> METADATA_COMMIT -> TEMPORARY_FILE_CLEANUP -> COMPLETED.
Any failure parks the job in FAILED with the stage it failed in; ``run_drive_stages`` on the same job resumes there.
A job completes only with a verified Drive file, and the workspace is deleted only after that.
"""

from __future__ import annotations

from collections.abc import Callable

from reckon_sales_agent.contracts.errors import PermissionDenied, SalesAgentError
from reckon_sales_agent.storage import schema as s
from reckon_sales_agent.storage.drive_errors import classify, scrub
from reckon_sales_agent.storage.ports import JobStore
from reckon_sales_agent.storage.schema import InvalidTransition, JobSnapshot, next_state
from reckon_sales_agent.storage.service import DriveStorageService
from reckon_sales_agent.storage.workspace import WorkspaceManager

DRIVE_STAGES = (s.DRIVE_UPLOAD, s.DRIVE_VERIFICATION, s.METADATA_COMMIT, s.TEMPORARY_FILE_CLEANUP)
MAX_ATTEMPTS = 5


def advance(store: JobStore, job: JobSnapshot, new: str) -> None:
    previous = job.status
    job.status = next_state(job.status, new, job.failed_at_state)
    if previous == s.FAILED:
        job.failed_at_state, job.error_code = None, ""
    store.save(job)


def fail(store: JobStore, job: JobSnapshot, err: SalesAgentError) -> None:
    if job.status != s.FAILED:
        job.failed_at_state = job.status
        job.status = next_state(job.status, s.FAILED)
    job.attempts += 1
    job.error_code = err.code
    job.extra["error_detail"] = scrub(err.detail)
    store.save(job)


def complete_guard(job: JobSnapshot) -> None:
    if not (job.drive_verified and job.output_drive_file_id):
        raise InvalidTransition("a job cannot complete without a verified Drive file")


def run_drive_stages(job_name: str, company: str, store: JobStore, service: DriveStorageService,
                     workspaces: WorkspaceManager,
                     commit_metadata: Callable[[JobSnapshot], None] | None = None) -> JobSnapshot:
    """Run or resume the Drive stages. Returns the job; a failure leaves it FAILED (state and workspace kept)."""
    job = store.load(job_name)
    if job is None or job.company != company:
        raise PermissionDenied("That job cannot be found.", "job missing or other company", code="permission_denied")
    if job.status == s.COMPLETED:
        return job                                          # idempotent: nothing to do
    if job.status == s.FAILED:
        if job.attempts >= MAX_ATTEMPTS or job.failed_at_state not in DRIVE_STAGES:
            return job                                      # needs a person (or an earlier stage) to act
        advance(store, job, job.failed_at_state)
    elif job.status == s.QUALITY_CHECK:
        advance(store, job, s.DRIVE_UPLOAD)
    elif job.status not in DRIVE_STAGES:
        raise InvalidTransition(f"{job.status} is not a Drive stage")

    try:
        while job.status != s.COMPLETED:
            stage = job.status
            if stage == s.DRIVE_UPLOAD:
                if not (job.output_drive_file_id and job.drive_verified):
                    path = workspaces.file_path(job.name, job.temp_file)
                    folder = s.DriveRef(job.folder_id)
                    result = service.upload(company, str(path), folder, job.idempotency_key, job.mime_type,
                                            job.expected_sha256)
                    job.output_drive_file_id, job.drive_verified = result.file_id, result.verified
                advance(store, job, s.DRIVE_VERIFICATION)
            elif stage == s.DRIVE_VERIFICATION:
                complete_guard(job)                         # upload() verified the read-back; record must show it
                advance(store, job, s.METADATA_COMMIT)
            elif stage == s.METADATA_COMMIT:
                complete_guard(job)
                if commit_metadata:
                    commit_metadata(job)                    # must be idempotent: it may run again after a crash
                advance(store, job, s.TEMPORARY_FILE_CLEANUP)
            elif stage == s.TEMPORARY_FILE_CLEANUP:
                complete_guard(job)
                workspaces.release(job.name)
                job.extra["cleanup_status"] = "Done"
                advance(store, job, s.COMPLETED)
    except InvalidTransition:
        raise
    except Exception as exc:  # noqa: BLE001
        fail(store, job, classify(exc))
    return job
