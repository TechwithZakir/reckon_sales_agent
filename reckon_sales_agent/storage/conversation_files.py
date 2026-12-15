"""Customer files that arrive in Conversations (website visitor uploads, email attachments) go to the Company's own Google
Drive, and only there (contracts.md 6; CLAUDE.md: Drive is the only persistent store for customer media).

``upload_inbound_attachment`` and ``open_attachment`` are the two functions the Conversations channels call. The bytes are
held in the temporary workspace only while the upload runs and are removed as soon as Drive has the verified copy. Files go
in a "Conversation Files" folder under the Company's Drive root. A file of one Company can never be opened for another:
``open_stream`` checks the Company mark Drive keeps on every file this app saved.

Owner: CA3 (written at the owner's request; the Drive module's own files are unchanged).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator

from reckon_sales_agent.contracts.errors import SalesAgentError
from reckon_sales_agent.conversations.errors import ChannelError
from reckon_sales_agent.conversations.types import AttachmentRef
from reckon_sales_agent.storage.schema import DriveRef

PURPOSE = "conversation_files"
FOLDER_NAME = "Conversation Files"
MAX_BYTES = 10 * 1024 * 1024
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._\- ]+")
DRIVE_DOWN = "Google Drive is not connected for this company, so files cannot be received yet."


def _defaults():
    from reckon_sales_agent.storage import frappe_adapters

    return frappe_adapters.build_service(), frappe_adapters.workspace_manager()


def _folder(service, company: str) -> DriveRef:
    """The Company's Conversation Files folder, made on first use under its Drive root (found again by ID afterwards)."""
    known = service.folders.get(company, PURPOSE, None)
    api = service._api(company)
    root = service._root(api, company)
    if known:
        try:
            meta = service._call(lambda: api.get(known.folder_id))
            if meta and not meta.get("trashed") and root.folder_id in (meta.get("parents") or []):
                return known
        except SalesAgentError:
            pass
        service.folders.delete(company, known.folder_id)
    found = service._call(lambda: api.find(root.folder_id, name=FOLDER_NAME, folders_only=True,
                                           app_properties=service._props(company)))
    meta = found[0] if found else service._call(lambda: api.create_folder(FOLDER_NAME, root.folder_id, service._props(company)))
    ref = DriveRef(meta["id"], FOLDER_NAME, PURPOSE, None)
    service.folders.save(company, ref, root.folder_id)
    return ref


def _data(stream) -> bytes:
    data = stream if isinstance(stream, (bytes, bytearray)) else stream.read()
    if not data or len(data) > MAX_BYTES:
        raise ChannelError("This file is empty or larger than 10 MB.")
    return bytes(data)


def upload_inbound_attachment(company: str, name: str, mime: str, stream, *, service=None, workspace=None) -> AttachmentRef:
    """Save a received file in the Company's Drive. Returns the Drive file id and facts (never the bytes or a link)."""
    if not company:
        raise ChannelError("Choose a company first.")
    data = _data(stream)
    digest = hashlib.sha256(data).hexdigest()
    clean = re.sub(r"\.{2,}", ".", _SAFE_NAME.sub("_", str(name or "file")))[:100].lstrip("._- ").rstrip(". ") or "file"
    try:
        if service is None or workspace is None:
            service, workspace = _defaults()
        folder = _folder(service, company)
        job = "conv-" + digest[:40]
        path = workspace.write(job, clean, [data])
        try:
            saved = service.upload(company, str(path), folder, f"conv:{digest}", mime or "application/octet-stream", digest)
        finally:
            workspace.release(job)  # the verified copy is in Drive (or the upload failed): the temporary copy goes either way
    except SalesAgentError as exc:
        raise ChannelError(exc.message_for_user or DRIVE_DOWN) from None
    return AttachmentRef(drive_file_id=saved.file_id, name=clean, mime=saved.mime, size=saved.size, scan_state="Skipped")


def open_attachment(company: str, drive_file_id: str, *, service=None) -> Iterator[bytes]:
    """The bytes of a file this Company saved. Another Company's file, a missing one and a trashed one answer the same."""
    if service is None:
        service, _workspace = _defaults()
    try:
        yield from service.open_stream(company, drive_file_id)
    except SalesAgentError as exc:
        raise ChannelError(exc.message_for_user or "This file cannot be opened.") from None
