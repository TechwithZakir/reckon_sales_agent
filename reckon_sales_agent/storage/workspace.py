"""Temporary job workspaces (ADR-009, RSA-606). Pure filesystem logic; the scratch root is passed in.

* One directory per job, named by an opaque job id, under the scratch root only.
* Every file name is checked: no separators, no parents, no absolute paths, no links out of the workspace.
* Deletion happens only through ``release`` (called after Drive verification) or the sweeper in ``cleanup``.
"""

from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path

from reckon_sales_agent.contracts.errors import ValidationFailed

JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{5,63}$")
FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\- ]{0,119}$")
DEFAULT_RETENTION_HOURS = 24
DEFAULT_MAX_BYTES = 2 * 1024 ** 3


class UnsafePath(ValidationFailed):
    code = "unsafe_path"


def safe_job_id(job_id: str) -> str:
    if not isinstance(job_id, str) or not JOB_ID.match(job_id) or ".." in job_id:
        raise UnsafePath("This job cannot be processed.", "invalid job id")
    return job_id


def safe_file_name(name: str) -> str:
    if (not isinstance(name, str) or not FILE_NAME.match(name) or ".." in name or name.endswith((" ", "."))
            or "/" in name or "\\" in name or ":" in name):
        raise UnsafePath("This file name cannot be used.", "invalid file name")
    return name


class WorkspaceManager:
    def __init__(self, scratch_root: str | os.PathLike, retention_hours: float = DEFAULT_RETENTION_HOURS,
                 max_bytes: int = DEFAULT_MAX_BYTES):
        if not scratch_root:
            raise UnsafePath("Temporary storage is not set up.", "scratch root missing")
        self.root = Path(scratch_root).resolve()
        self.retention_seconds = float(retention_hours) * 3600
        self.max_bytes = int(max_bytes)

    # -- paths ---------------------------------------------------------------------------------------------
    def job_dir(self, job_id: str) -> Path:
        path = (self.root / safe_job_id(job_id)).resolve()
        if path.parent != self.root:
            raise UnsafePath("This job cannot be processed.", "workspace escapes scratch root")
        return path

    def file_path(self, job_id: str, name: str) -> Path:
        base = self.job_dir(job_id)
        path = (base / safe_file_name(name)).resolve()
        if path.parent != base:
            raise UnsafePath("This file name cannot be used.", "file escapes workspace")
        return path

    # -- lifecycle -----------------------------------------------------------------------------------------
    def allocate(self, job_id: str) -> Path:
        path = self.job_dir(job_id)
        self.root.mkdir(parents=True, exist_ok=True)
        path.mkdir(mode=0o700, exist_ok=True)
        return path

    def write(self, job_id: str, name: str, chunks) -> Path:
        """Write bytes (an iterable of chunks) into the job workspace, refusing anything over the size limit."""
        self.allocate(job_id)
        path = self.file_path(job_id, name)
        written = 0
        try:
            with open(path, "wb") as handle:
                for chunk in chunks:
                    written += len(chunk)
                    if written > self.max_bytes:
                        raise ValidationFailed("This file is too large to process.", "workspace size limit")
                    handle.write(chunk)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return path

    def release(self, job_id: str) -> bool:
        """Delete a job's workspace. Callers must have a verified Drive file first (see ``jobs``)."""
        path = self.job_dir(job_id)
        if path.is_symlink():
            path.unlink()
            return True
        if not path.is_dir():
            return False
        shutil.rmtree(path)
        return True

    # -- inspection used by the sweeper --------------------------------------------------------------------
    def list_job_ids(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(p.name for p in self.root.iterdir() if p.is_dir() and not p.is_symlink() and JOB_ID.match(p.name))

    def age_seconds(self, job_id: str, now: float | None = None) -> float:
        path = self.job_dir(job_id)
        newest = path.stat().st_mtime
        for child in path.rglob("*"):
            try:
                newest = max(newest, child.lstat().st_mtime)
            except OSError:
                continue
        return (now or time.time()) - newest

    def size_bytes(self, job_id: str) -> int:
        return sum(p.stat().st_size for p in self.job_dir(job_id).rglob("*") if p.is_file() and not p.is_symlink())

    def is_expired(self, job_id: str, now: float | None = None) -> bool:
        return self.age_seconds(job_id, now) > self.retention_seconds
