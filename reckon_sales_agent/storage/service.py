"""StorageService (contracts.md section 6) over Google Drive: folders, idempotent verified upload, references.

Tenant safety: every call resolves credentials for the *given* Company only; files and folders carry the Company in
Drive ``appProperties`` and are refused when it differs. Nothing here deletes a local file, makes a Drive file
public, or writes anything outside Drive.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import time
from collections.abc import Callable, Iterator

from reckon_sales_agent.contracts.errors import (
    PermissionDenied,
    StorageNotConnected,
    StorageUploadFailed,
    ValidationFailed,
)
from reckon_sales_agent.storage.credentials import CredentialManager
from reckon_sales_agent.storage.drive_client import DriveApi
from reckon_sales_agent.storage.drive_errors import (
    FIX_FILE,
    MESSAGES,
    REPICK_FOLDER,
    WAIT_RETRY,
    classify,
    scrub,
    with_retry,
)
from reckon_sales_agent.storage.ports import ConnectionRepo, FolderRepo
from reckon_sales_agent.storage.schema import (
    CAMPAIGN_PURPOSES,
    FOLDER_LAYOUT,
    FOLDER_MIME,
    IDEMPOTENCY_PROPERTY,
    PURPOSE_CAMPAIGN,
    PURPOSE_ROOT,
    ROOT_FOLDER_NAME,
    TENANT_PROPERTY,
    ConnectionStatus,
    DriveFile,
    DriveRef,
    TokenSet,
)

SHA_PROPERTY = "rsa_sha256"
IDEM_KEY = re.compile(r"^[A-Za-z0-9_.:\-]{8,128}$")
CAMPAIGN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\- ]{0,79}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


def idem_value(tenant_id: str, key: str) -> str:
    """The stored form of an idempotency key: scoped to the Company, short enough for appProperties."""
    return hashlib.sha256(f"{tenant_id}\x00{key}".encode()).hexdigest()[:48]


def file_sha256(path: str, chunk: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


class DriveStorageService:
    def __init__(self, connections: ConnectionRepo, folders: FolderRepo, credentials: CredentialManager,
                 api_factory: Callable[[TokenSet], DriveApi], sleep: Callable[[float], None] = time.sleep):
        self.connections, self.folders, self.credentials = connections, folders, credentials
        self.api_factory, self.sleep = api_factory, sleep

    # -- helpers -------------------------------------------------------------------------------------------
    def _api(self, tenant_id: str) -> DriveApi:
        if not tenant_id:
            raise PermissionDenied("Choose a company first.", "tenant missing", code="permission_denied")
        return self.api_factory(self.credentials.tokens_for(tenant_id))

    def _call(self, fn):
        return with_retry(fn, sleep=self.sleep)

    @staticmethod
    def _props(tenant_id: str, **extra) -> dict:
        return {TENANT_PROPERTY: tenant_id, **extra}

    def connection_status(self, tenant_id: str) -> ConnectionStatus:
        return self.credentials.status(tenant_id)

    # -- folders -------------------------------------------------------------------------------------------
    def ensure_folder(self, tenant_id: str, purpose: str, campaign_id: str | None = None) -> DriveRef:
        if purpose != PURPOSE_ROOT and purpose not in FOLDER_LAYOUT:
            raise ValidationFailed("That folder is not available.", f"unknown purpose {purpose!r}")
        needs_campaign = purpose in CAMPAIGN_PURPOSES
        if needs_campaign and not (campaign_id and CAMPAIGN_ID.match(campaign_id)):
            raise ValidationFailed("A campaign is needed for this folder.", "campaign id missing or unsafe")
        if not needs_campaign:
            campaign_id = None
        api = self._api(tenant_id)
        return self._ensure(api, tenant_id, purpose, campaign_id)

    def _root(self, api: DriveApi, tenant_id: str) -> DriveRef:
        record = self.connections.get(tenant_id)
        if not record or not record.root_folder_id:
            raise StorageNotConnected(MESSAGES[REPICK_FOLDER], "root folder not chosen", code=REPICK_FOLDER)
        try:
            meta = self._call(lambda: api.get(record.root_folder_id))
        except StorageUploadFailed as exc:
            if exc.code == REPICK_FOLDER:
                raise StorageNotConnected(MESSAGES[REPICK_FOLDER], "root folder missing", code=REPICK_FOLDER) from None
            raise
        if meta.get("trashed") or meta.get("mimeType") != FOLDER_MIME:
            raise StorageNotConnected(MESSAGES[REPICK_FOLDER], "root folder trashed or not a folder",
                                      code=REPICK_FOLDER)
        return DriveRef(record.root_folder_id, record.root_folder_name or meta.get("name", ""), PURPOSE_ROOT)

    def _ensure(self, api: DriveApi, tenant_id: str, purpose: str, campaign_id: str | None) -> DriveRef:
        if purpose == PURPOSE_ROOT:
            return self._root(api, tenant_id)
        name, parent_purpose = FOLDER_LAYOUT[purpose]
        parent = self._ensure(api, tenant_id, parent_purpose,
                              campaign_id if parent_purpose in CAMPAIGN_PURPOSES else None)
        if purpose == PURPOSE_CAMPAIGN:
            name = campaign_id
        known = self.folders.get(tenant_id, purpose, campaign_id)
        if known:
            try:
                meta = self._call(lambda: api.get(known.folder_id))
            except StorageUploadFailed as exc:
                if exc.code != REPICK_FOLDER:
                    raise
                meta = None             # deleted in Drive: forget it and rebuild below
            if meta and not meta.get("trashed") and parent.folder_id in (meta.get("parents") or []) \
                    and (meta.get("appProperties") or {}).get(TENANT_PROPERTY) == tenant_id:
                return known
            self.folders.delete(tenant_id, known.folder_id)
        # Re-use a folder an earlier (interrupted) run already made: no duplicates.
        found = self._call(lambda: api.find(parent.folder_id, name=name, folders_only=True,
                                            app_properties={TENANT_PROPERTY: tenant_id}))
        meta = found[0] if found else self._call(
            lambda: api.create_folder(name, parent.folder_id, self._props(tenant_id)))
        ref = DriveRef(meta["id"], name, purpose, campaign_id)
        self.folders.save(tenant_id, ref, parent.folder_id)
        return ref

    # -- upload --------------------------------------------------------------------------------------------
    def upload(self, tenant_id: str, local_path: str, folder: DriveRef, idempotency_key: str, mime: str,
               sha256: str) -> DriveFile:
        """Upload once per key, read it back and compare size and sha256. The local file is never touched."""
        if not IDEM_KEY.match(idempotency_key or ""):
            raise ValidationFailed("This file cannot be saved.", "idempotency key invalid")
        if not SHA256.match(sha256 or ""):
            raise ValidationFailed("This file cannot be saved.", "sha256 invalid")
        if not mime or len(mime) > 100 or "/" not in mime:
            raise ValidationFailed("This file type cannot be saved.", "mime invalid")
        api = self._api(tenant_id)          # not connected or revoked: stop before reading the file
        try:
            info = os.lstat(local_path)
        except OSError:
            raise ValidationFailed("The file to save is missing.", "temp file missing", code="temp_missing") from None
        if not stat.S_ISREG(info.st_mode):
            raise ValidationFailed("This file cannot be saved.", "not a regular file")
        if file_sha256(local_path) != sha256:
            raise ValidationFailed("The file changed before it could be saved. Please generate it again.",
                                   "local checksum differs from expected", code="checksum_mismatch")
        if not folder or not (self.folders.owns(tenant_id, folder.folder_id)
                              or folder.folder_id == self._root(api, tenant_id).folder_id):
            raise PermissionDenied("That folder does not belong to this company.", "folder not owned",
                                   code="permission_denied")
        marker = idem_value(tenant_id, idempotency_key)
        name = os.path.basename(local_path)

        def find_or_upload() -> dict:
            # The look-up is part of every attempt: when Google stored the file but the reply was lost, the retry
            # finds that file by its idempotency marker instead of uploading a second copy.
            existing = api.find(folder.folder_id, app_properties={IDEMPOTENCY_PROPERTY: marker})
            if existing:
                return existing[0]
            return api.upload(local_path, name, folder.folder_id, mime,
                              self._props(tenant_id, **{IDEMPOTENCY_PROPERTY: marker, SHA_PROPERTY: sha256}))

        meta = self._call(find_or_upload)
        return self._verify(api, tenant_id, meta, folder.folder_id, mime, sha256, info.st_size)

    def _verify(self, api: DriveApi, tenant_id: str, meta: dict, folder_id: str, mime: str, sha256: str,
                size: int) -> DriveFile:
        file_id = meta["id"]

        def read_back():
            digest, total = hashlib.sha256(), 0
            for chunk in api.download(file_id):
                digest.update(chunk)
                total += len(chunk)
            return digest.hexdigest(), total

        got, total = self._call(read_back)
        if got != sha256 or total != size:
            try:        # a bad copy must not satisfy the next retry's idempotency lookup
                self._call(lambda: api.trash(file_id))
            except Exception:  # noqa: BLE001
                pass
            raise StorageUploadFailed(MESSAGES[WAIT_RETRY], "read-back checksum or size differs", code=WAIT_RETRY)
        return DriveFile(file_id, folder_id, meta.get("name", ""), mime, total, got, True)

    # -- references and reads ------------------------------------------------------------------------------
    def get_reference(self, tenant_id: str, file_id: str) -> DriveFile:
        api = self._api(tenant_id)
        return self._reference(api, tenant_id, file_id)

    def _reference(self, api: DriveApi, tenant_id: str, file_id: str) -> DriveFile:
        if not isinstance(file_id, str) or not re.match(r"^[A-Za-z0-9_\-]{10,200}$", file_id):
            raise ValidationFailed("That file cannot be found.", "file id invalid")
        try:
            meta = self._call(lambda: api.get(file_id))
        except StorageUploadFailed as exc:
            if exc.code == REPICK_FOLDER:       # 404: do not reveal whether the id exists elsewhere
                raise PermissionDenied("That file cannot be opened.", "not found", code="permission_denied") from None
            raise
        props = meta.get("appProperties") or {}
        if meta.get("trashed") or props.get(TENANT_PROPERTY) != tenant_id:
            raise PermissionDenied("That file cannot be opened.", "tenant mismatch or trashed", code="permission_denied")
        parents = meta.get("parents") or [""]
        return DriveFile(meta["id"], parents[0], meta.get("name", ""), meta.get("mimeType", ""),
                         int(meta.get("size") or 0), props.get(SHA_PROPERTY, ""), False)

    def open_stream(self, tenant_id: str, file_id: str) -> Iterator[bytes]:
        api = self._api(tenant_id)
        self._reference(api, tenant_id, file_id)
        yield from api.download(file_id)

    # -- root folder ---------------------------------------------------------------------------------------
    def verify_picked_folder(self, tenant_id: str, folder_id: str) -> dict:
        """Check a folder the person chose in Google's Picker (server side of the Picker flow).

        ``drive.file`` cannot browse Drive: the app can open a folder only when the person picked it (or the app made
        it). So the browser sends the picked ID, and the server checks, with this Company's own token, that the folder
        can be read, is a real folder, is not in the bin, is not marked as another Company's, and that files can be
        added to it. Returns facts for display; changes nothing in Drive or the database.
        """
        api = self._api(tenant_id)
        if not isinstance(folder_id, str) or not re.match(r"^[A-Za-z0-9_\-]{10,200}$", folder_id):
            raise ValidationFailed("That folder cannot be used.", "folder id invalid")
        try:
            meta = self._call(lambda: api.get(folder_id))
        except StorageUploadFailed as exc:
            if exc.code == REPICK_FOLDER:
                raise ValidationFailed("That folder cannot be found or opened. Choose it again with the folder picker.",
                                       "root not accessible", code=REPICK_FOLDER) from None
            raise
        if meta.get("mimeType") != FOLDER_MIME or meta.get("trashed"):
            raise ValidationFailed("Please choose a folder.", "not a folder")
        owner = (meta.get("appProperties") or {}).get(TENANT_PROPERTY)
        if owner and owner != tenant_id:
            raise PermissionDenied("That folder belongs to another company.", "folder tenant mismatch",
                                   code="permission_denied")
        capabilities = meta.get("capabilities") or {}
        if capabilities.get("canAddChildren") is False:
            raise ValidationFailed("You cannot add files to that folder. Choose a folder you can edit.",
                                   "folder not writable", code=REPICK_FOLDER)
        return {"folder_id": meta["id"], "name": meta.get("name", ""), "writable": capabilities.get("canAddChildren") is not False,
                "marked": owner == tenant_id}

    def select_root(self, tenant_id: str, folder_id: str | None = None) -> DriveRef:
        """Use an existing folder the app may see (picked in Google's Picker), or create 'Reckon Sales Agent'.

        Changing the root forgets the old purpose folders (they belong to the old tree); new ones are made on demand
        under the new root. Nothing in the old tree is moved, copied or deleted. Files already saved there keep their
        Drive IDs, which stay valid.
        """
        if folder_id:
            info = self.verify_picked_folder(tenant_id, folder_id)
            api = self._api(tenant_id)
            meta = {"id": info["folder_id"], "name": info["name"]}
            if not info["marked"]:      # mark it ours so every later read can prove the Company (app-private, invisible)
                try:
                    self._call(lambda: api.set_properties(info["folder_id"], self._props(tenant_id)))
                except StorageUploadFailed:
                    pass                # not fatal: ensure_folder re-checks the parent chain on every use
        else:
            api = self._api(tenant_id)
            meta = self._call(lambda: api.create_folder(ROOT_FOLDER_NAME, None, self._props(tenant_id)))
        record = self.connections.get(tenant_id)
        if record and record.root_folder_id and record.root_folder_id != meta["id"]:
            self.folders.delete_all(tenant_id)      # the old tree belongs to the old root
        self.connections.set_root(tenant_id, meta["id"], meta.get("name", ""))
        return DriveRef(meta["id"], meta.get("name", ""), PURPOSE_ROOT)

    adopt_picked_folder = select_root   # the Picker flow names it this way: same checks, same result

    def ensure_standard_structure(self, tenant_id: str) -> list[DriveRef]:
        """Create (or find) the fixed folders under the root: Media Studio, Brand Assets, Reference Media, Shared
        Templates and Campaigns (blueprint 8.3). Campaign folders are made when the first picture of a campaign is saved.
        Safe to run again: existing folders are reused, never duplicated."""
        api = self._api(tenant_id)
        fixed = [p for p in FOLDER_LAYOUT if p not in CAMPAIGN_PURPOSES]
        return [self._ensure(api, tenant_id, purpose, None) for purpose in fixed]

    def root_health(self, tenant_id: str) -> dict:
        """Is the connection usable and the root folder still there? Never raises for a revoked connection: the state
        and the plain-language next step are the answer (the Drive page shows it)."""
        status = self.connection_status(tenant_id)
        out = {"connection": status, "root_folder_id": "", "root_ok": False, "next_step": ""}
        record = self.connections.get(tenant_id)
        out["root_folder_id"] = record.root_folder_id if record else ""
        if status != "connected":
            out["next_step"] = MESSAGES["reconnect"] if status != "missing" else "Connect your Google Drive."
            return out
        try:
            self._root(self._api(tenant_id), tenant_id)
            out["root_ok"] = True
            touch = getattr(self.connections, "touch_verified", None)
            if touch:
                touch(tenant_id)            # "last verification" of the connection (blueprint 8.4)
        except (StorageNotConnected, StorageUploadFailed) as exc:
            out["next_step"] = exc.message_for_user
        return out

    def storage_usage(self, tenant_id: str) -> dict:
        """The customer's Drive space, for the usage page (blueprint 6.4 "Drive: customer storage consumption where
        available"): ``{"used_bytes": int, "limit_bytes": int | None}``. Empty values when Google does not say."""
        quota = self._call(lambda: self._api(tenant_id).storage_quota()) or {}
        used = int(quota.get("usage") or 0)
        limit = int(quota["limit"]) if quota.get("limit") else None
        return {"used_bytes": used, "limit_bytes": limit}

    # -- files the person picked ---------------------------------------------------------------------------
    def trash_file(self, tenant_id: str, file_id: str) -> bool:
        """Move one of this Company's files to the Drive trash (used when a contact is erased). A file that is already
        gone or trashed counts as done; a file of another Company is refused."""
        api = self._api(tenant_id)
        if not isinstance(file_id, str) or not re.match(r"^[A-Za-z0-9_\-]{10,200}$", file_id):
            raise ValidationFailed("That file cannot be found.", "file id invalid")
        try:
            meta = self._call(lambda: api.get(file_id))
        except StorageUploadFailed as exc:
            if exc.code == REPICK_FOLDER:
                return True
            raise
        if meta.get("trashed"):
            return True
        if (meta.get("appProperties") or {}).get(TENANT_PROPERTY) != tenant_id:
            raise PermissionDenied("That file cannot be removed.", "tenant mismatch", code="permission_denied")
        self._call(lambda: api.trash(file_id))
        return True

    def adopt_file(self, tenant_id: str, file_id: str, max_bytes: int = 8 * 1024 * 1024) -> DriveFile:
        """Accept a picture the person picked in Google's Picker (a product photograph or a logo) as a reference.

        The file stays where it is. The app reads its facts, refuses other Companies' files and non-pictures, and marks
        it with the Company so later reads pass the tenant check. Content is read by the caller through ``open_stream``.
        """
        api = self._api(tenant_id)
        if not isinstance(file_id, str) or not re.match(r"^[A-Za-z0-9_\-]{10,200}$", file_id):
            raise ValidationFailed("That file cannot be found.", "file id invalid")
        try:
            meta = self._call(lambda: api.get(file_id))
        except StorageUploadFailed as exc:
            if exc.code == REPICK_FOLDER:
                raise ValidationFailed("That file cannot be found or opened. Choose it again with the file picker.",
                                       "file not accessible", code=REPICK_FOLDER) from None
            raise
        owner = (meta.get("appProperties") or {}).get(TENANT_PROPERTY)
        if meta.get("trashed") or (owner and owner != tenant_id):
            raise PermissionDenied("That file cannot be opened.", "tenant mismatch or trashed", code="permission_denied")
        if meta.get("mimeType") not in ("image/png", "image/jpeg", "image/webp"):
            raise ValidationFailed("Please choose a PNG, JPEG or WebP picture.", "not a supported picture type")
        size = int(meta.get("size") or 0)
        if size <= 0 or size > max_bytes:
            raise ValidationFailed("That picture is empty or too large to use as a reference.", "reference size")
        if owner != tenant_id:
            try:
                self._call(lambda: api.set_properties(meta["id"], {**(meta.get("appProperties") or {}),
                                                                   **self._props(tenant_id)}))
            except StorageUploadFailed:
                raise ValidationFailed("That file cannot be used. Check that you can edit it.", "cannot mark file",
                                       code=FIX_FILE) from None
        parents = meta.get("parents") or [""]
        return DriveFile(meta["id"], parents[0], meta.get("name", ""), meta.get("mimeType", ""), size, "", False)


def upload_inbound_attachment(company: str, name: str, mime: str, data: bytes):
    """Store one customer file (received or sent in the support desk) in the Company's Drive and return its reference.

    The bytes go through a private temporary file that is removed straight away; nothing stays on this server."""
    import hashlib
    import uuid

    from reckon_sales_agent.conversations.types import AttachmentRef
    from reckon_sales_agent.storage import frappe_adapters
    from reckon_sales_agent.storage.schema import PURPOSE_CONVERSATIONS

    if not data:
        raise ValidationFailed("This file is empty.", "empty attachment")
    base = re.sub(r"[^A-Za-z0-9._\- ]", "_", os.path.basename(str(name or "file")))[:100].strip("._ ") or "file"
    if not base[0].isalnum():
        base = "f" + base
    job = "conv-" + uuid.uuid4().hex[:24]
    workspaces = frappe_adapters.workspace_manager()
    service = frappe_adapters.build_service()
    try:
        path = workspaces.write(job, base, [data])
        digest = hashlib.sha256(data).hexdigest()
        folder = service.ensure_folder(company, PURPOSE_CONVERSATIONS)
        stored = service.upload(company, str(path), folder, f"conv:{digest[:40]}", str(mime or "application/octet-stream"),
                                digest)
    finally:
        workspaces.release(job)
    return AttachmentRef(drive_file_id=stored.file_id, name=base, mime=stored.mime, size=stored.size, scan_state="Skipped")


def trash_file(company: str, file_id: str) -> bool:
    """See ``DriveStorageService.trash_file``; builds the service from the site's settings."""
    from reckon_sales_agent.storage import frappe_adapters

    return frappe_adapters.build_service().trash_file(company, file_id)


__all__ = ["DriveStorageService", "upload_inbound_attachment", "trash_file", "idem_value", "file_sha256", "scrub", "classify"]
