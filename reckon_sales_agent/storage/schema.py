"""Storage types, the Drive folder layout and the job state machine (pure: no Frappe, no Google SDK).

Contract: docs/architecture/contracts.md section 6. Drive file and folder IDs are canonical; names are display only.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Literal, Protocol

# Minimum viable scope (ADR-004). ``drive.file`` only lets the app see files and folders it created or that the
# person opened with the Google Picker; it cannot browse or read the rest of their Drive. See docs/storage-drive.md.
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER_MIME = "application/vnd.google-apps.folder"
IDEMPOTENCY_PROPERTY = "rsa_idem"      # appProperties key holding the upload idempotency key
TENANT_PROPERTY = "rsa_tenant"         # appProperties key holding the Company, checked on every read
ROOT_FOLDER_NAME = "Reckon Sales Agent"
MEDIA_STUDIO = "Media Studio"

# Folder purposes (blueprint 8.3). Campaign purposes need a campaign id; the others do not.
PURPOSE_ROOT = "root"
PURPOSE_STUDIO = "media_studio"
PURPOSE_BRAND = "brand_assets"
PURPOSE_REFERENCE = "reference_media"
PURPOSE_TEMPLATES = "shared_templates"
PURPOSE_CAMPAIGNS = "campaigns"
PURPOSE_CAMPAIGN = "campaign"
PURPOSE_IMAGES = "generated_images"
PURPOSE_VIDEOS = "generated_videos"
PURPOSE_VOICEOVERS = "voiceovers"
PURPOSE_CAROUSELS = "carousel_designs"
PURPOSE_CANVA = "canva_designs"
PURPOSE_APPROVED = "approved"
PURPOSE_ARCHIVE = "archive"
PURPOSE_CONVERSATIONS = "conversation_files"

# purpose -> (display name, parent purpose)
FOLDER_LAYOUT: dict[str, tuple[str, str]] = {
    PURPOSE_STUDIO: (MEDIA_STUDIO, PURPOSE_ROOT),
    PURPOSE_BRAND: ("Brand Assets", PURPOSE_STUDIO),
    PURPOSE_REFERENCE: ("Reference Media", PURPOSE_STUDIO),
    PURPOSE_TEMPLATES: ("Shared Templates", PURPOSE_STUDIO),
    PURPOSE_CAMPAIGNS: ("Campaigns", PURPOSE_STUDIO),
    PURPOSE_CAMPAIGN: ("", PURPOSE_CAMPAIGNS),  # named after the campaign id
    PURPOSE_IMAGES: ("Generated Images", PURPOSE_CAMPAIGN),
    PURPOSE_VIDEOS: ("Generated Videos", PURPOSE_CAMPAIGN),
    PURPOSE_VOICEOVERS: ("Voiceovers", PURPOSE_CAMPAIGN),
    PURPOSE_CAROUSELS: ("Carousel Designs", PURPOSE_CAMPAIGN),
    PURPOSE_CANVA: ("Canva Designs", PURPOSE_CAMPAIGN),
    PURPOSE_APPROVED: ("Approved", PURPOSE_CAMPAIGN),
    PURPOSE_ARCHIVE: ("Archive", PURPOSE_CAMPAIGN),
    PURPOSE_CONVERSATIONS: ("Conversation Files", PURPOSE_ROOT),  # files sent or received in the support desk
}
CAMPAIGN_PURPOSES = frozenset(p for p, (_n, parent) in FOLDER_LAYOUT.items() if parent == PURPOSE_CAMPAIGN) | {PURPOSE_CAMPAIGN}

ConnectionStatus = Literal["connected", "expired", "revoked", "missing"]


@dataclass(frozen=True)
class DriveRef:
    """A Drive folder. ``folder_id`` is canonical; ``name`` is for display."""
    folder_id: str
    name: str = ""
    purpose: str = ""
    campaign_id: str | None = None


@dataclass(frozen=True)
class DriveFile:
    """A verified Drive file. ``sha256`` is computed by reading the file back, never trusted from the upload reply."""
    file_id: str
    folder_id: str
    name: str
    mime: str
    size: int
    sha256: str
    verified: bool = True


@dataclass
class TokenSet:
    """OAuth credentials. Never logged, never returned to the browser, never part of an exception message."""
    access_token: str
    refresh_token: str = ""
    expires_at: float = 0.0          # epoch seconds
    scopes: tuple[str, ...] = ()
    account: str = ""                # Google account email or id, display only

    def __repr__(self) -> str:       # keep secrets out of tracebacks and logs
        return f"TokenSet(account={self.account!r}, expires_at={self.expires_at})"


class StorageService(Protocol):
    def ensure_folder(self, tenant_id: str, purpose: str, campaign_id: str | None) -> DriveRef: ...
    def upload(self, tenant_id: str, local_path: str, folder: DriveRef, idempotency_key: str,
               mime: str, sha256: str) -> DriveFile: ...
    def get_reference(self, tenant_id: str, file_id: str) -> DriveFile: ...
    def open_stream(self, tenant_id: str, file_id: str) -> Iterator[bytes]: ...
    def connection_status(self, tenant_id: str) -> ConnectionStatus: ...


# --------------------------------------------------------------------------- job state machine

QUEUED, GENERATING, TEMPORARY_OUTPUT, QUALITY_CHECK = "QUEUED", "GENERATING", "TEMPORARY_OUTPUT", "QUALITY_CHECK"
DRIVE_UPLOAD, DRIVE_VERIFICATION, METADATA_COMMIT = "DRIVE_UPLOAD", "DRIVE_VERIFICATION", "METADATA_COMMIT"
TEMPORARY_FILE_CLEANUP, COMPLETED, FAILED = "TEMPORARY_FILE_CLEANUP", "COMPLETED", "FAILED"

STATES = (QUEUED, GENERATING, TEMPORARY_OUTPUT, QUALITY_CHECK, DRIVE_UPLOAD, DRIVE_VERIFICATION, METADATA_COMMIT,
          TEMPORARY_FILE_CLEANUP, COMPLETED, FAILED)
TERMINAL = frozenset({COMPLETED})
_ORDER = STATES[:-1]


class InvalidTransition(ValueError):
    pass


def can_transition(current: str, new: str, failed_at: str | None = None) -> bool:
    """Forward one step, or to FAILED from any open state; FAILED may only resume at the state it failed in."""
    if current not in STATES or new not in STATES or current in TERMINAL:
        return False
    if new == FAILED:
        return current != FAILED
    if current == FAILED:
        return bool(failed_at) and new == failed_at and failed_at in _ORDER
    return _ORDER.index(new) == _ORDER.index(current) + 1


def next_state(current: str, new: str, failed_at: str | None = None) -> str:
    if not can_transition(current, new, failed_at):
        raise InvalidTransition(f"{current} -> {new}")
    return new


@dataclass
class JobSnapshot:
    """The persisted facts the upload pipeline needs; mirrors Media Processing Job."""
    name: str
    company: str
    status: str = QUEUED
    failed_at_state: str | None = None
    idempotency_key: str = ""
    mime_type: str = ""
    expected_sha256: str = ""
    temp_file: str = ""              # relative to the job workspace
    folder_id: str = ""
    output_drive_file_id: str = ""
    drive_verified: bool = False
    attempts: int = 0
    error_code: str = ""
    extra: dict = field(default_factory=dict)
