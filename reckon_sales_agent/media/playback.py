"""Playing generated media in the page: what kind it is, which types may open inline, byte ranges, and the plain-word
state of each item. Pure functions (no Frappe), so every rule is tested without a database.

The browser never gets a Drive link or a token: it asks the server's file endpoint by asset name, and the server streams
the bytes after its own Company and permission checks.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

# Types the browser may show inline. Anything else is sent as a download, never opened in the page.
INLINE_TYPES = frozenset({
    "image/png", "image/jpeg", "image/webp", "image/gif",
    "video/mp4", "video/webm",
    "audio/mpeg", "audio/mp4", "audio/wav", "audio/x-wav", "audio/ogg", "audio/webm",
    "application/pdf",
})
RANGE_KINDS = frozenset({"video", "audio"})
_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")
_EXT = {"png": "image", "jpg": "image", "jpeg": "image", "webp": "image", "gif": "image", "mp4": "video",
        "webm": "video", "mov": "video", "mp3": "audio", "wav": "audio", "m4a": "audio", "ogg": "audio",
        "pdf": "document", "doc": "document", "docx": "document", "txt": "document"}


def kind_for(asset_type: str | None, mime_type: str | None, filename: str | None = None) -> str:
    """image, video, audio, document or other."""
    mime = (mime_type or "").lower()
    for prefix in ("image", "video", "audio"):
        if mime.startswith(prefix + "/"):
            return prefix
    if mime == "application/pdf" or mime.startswith("text/"):
        return "document"
    kind = (asset_type or "").lower()
    if kind in ("image", "video", "audio", "document"):
        return kind
    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    return _EXT.get(ext, "other")


def serve_type(mime_type: str | None) -> tuple[str, bool]:
    """(content type to send, may open inline). A type off the allowlist becomes an octet-stream download."""
    mime = (mime_type or "").lower().strip()
    if mime in INLINE_TYPES:
        return mime, True
    return "application/octet-stream", False


def parse_range(header: str | None, size: int | None) -> tuple[int, int | None] | None:
    """A single 'bytes=a-b' range as (start, end or None). Anything else is ignored (the whole file is sent)."""
    match = _RANGE.match((header or "").strip())
    if not match or (not match.group(1) and not match.group(2)):
        return None
    if not match.group(1):  # suffix range needs the size
        if size is None:
            return None
        count = int(match.group(2))
        return (max(0, size - count), size - 1) if count else None
    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else None
    if end is not None and end < start:
        return None
    return start, end


def slice_chunks(chunks: Iterable[bytes], start: int, end: int | None) -> Iterator[bytes]:
    """Yield bytes start..end (inclusive) from an iterator of byte chunks."""
    pos = 0
    for chunk in chunks:
        nxt = pos + len(chunk)
        if nxt > start:
            lo = max(0, start - pos)
            hi = len(chunk) if end is None else min(len(chunk), end + 1 - pos)
            if hi > lo:
                yield chunk[lo:hi]
        pos = nxt
        if end is not None and pos > end:
            return


@dataclass(frozen=True)
class RangePlan:
    status: int                      # 200, 206 or 416
    headers: dict[str, str]
    start: int | None = None
    end: int | None = None


def plan_range(header: str | None, size: int | None, allow: bool) -> RangePlan:
    """What to answer for a Range header. ``allow`` is False for downloads, which always send the whole file."""
    wanted = parse_range(header, size) if allow else None
    if not wanted:
        return RangePlan(200, {"Content-Length": str(size)} if size is not None and allow else {})
    start, end = wanted
    if size is not None:
        if start >= size:
            return RangePlan(416, {"Content-Range": f"bytes */{size}"})
        end = size - 1 if end is None else min(end, size - 1)
        return RangePlan(206, {"Content-Range": f"bytes {start}-{end}/{size}", "Content-Length": str(end - start + 1)},
                         start, end)
    if end is None:  # "from here to the end" of an unknown length has no valid Content-Range: send the whole file
        return RangePlan(200, {})
    return RangePlan(206, {"Content-Range": f"bytes {start}-{end}/*"}, start, end)


# --------------------------------------------------------------------------- what the page shows

_WAITING = {"queued", "generating", "quality_check", "uploading", "running", "planning"}
_BLOCKED = {"blocked", "paused"}


def empty_parts(kind: str, status: str | None) -> tuple[str, str]:
    """(sentence with {0}, the thing in it). Kept apart so the page can translate each before joining them."""
    what = {"video": "video", "audio": "audio", "document": "document"}.get(kind, "picture")
    state = (status or "").lower()
    if state in _WAITING:
        return "This {0} is still being made.", what
    if state in _BLOCKED:
        return "This {0} is on hold. Check the log below to see why.", what
    if state == "needs_review":
        return "This {0} is ready and waiting for a look.", what
    if state in ("failed", "error"):
        return "This {0} could not be made. The log below says why.", what
    if state == "cancelled":
        return "This {0} was cancelled.", what
    return "There is no {0} to show yet.", what


def empty_message(kind: str, status: str | None) -> str:
    """The plain sentence shown where the media would be (English; the API translates the parts)."""
    sentence, what = empty_parts(kind, status)
    return sentence.format(what)


def drive_message(connected: bool | None) -> str | None:
    """None when Drive is fine; otherwise the plain reason nothing can be played."""
    if connected is False:
        return "Google Drive is not connected, so the file cannot be shown. Connect it in Settings."
    return None


@dataclass(frozen=True)
class Item:
    asset: str
    kind: str
    filename: str
    mime_type: str
    slide: int | None
    revision: int
    inline: bool
    state: str                       # ready, waiting, missing
    message: str
    can_download: bool

    def as_dict(self) -> dict:
        return {"asset": self.asset, "kind": self.kind, "filename": self.filename, "mime_type": self.mime_type,
                "slide": self.slide, "revision": self.revision, "inline": self.inline, "state": self.state,
                "message": self.message, "can_download": self.can_download}


NOT_STORED = "This file is not stored in Drive yet."


def build_item(view: dict, can_download: bool, drive_ok: bool | None = True, has_file: bool | None = True) -> Item:
    """One playable item from an asset's view. A file that is not on the allowlist is offered as a download only.

    ``has_file`` is False when the asset has no Drive file and no waiting draft: there is nothing to stream."""
    mime, inline = serve_type(view.get("mime_type"))
    kind = kind_for(view.get("asset_type"), view.get("mime_type"), view.get("filename"))
    blocked = (NOT_STORED if has_file is False else None) or drive_message(drive_ok)
    state = "ready" if not blocked else "missing"
    return Item(asset=str(view.get("name") or ""), kind=kind, filename=str(view.get("filename") or ""),
                mime_type=mime, slide=view.get("slide") or None, revision=int(view.get("revision") or 1),
                inline=inline and not blocked, state=state, message=blocked or "", can_download=bool(can_download))
