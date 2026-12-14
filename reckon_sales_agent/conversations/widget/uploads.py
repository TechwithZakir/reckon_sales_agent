"""Visitor upload rules (design 8.2): type allowlist, magic bytes, size, name. Pure. Owner: CA3.

Files go to the Company's Drive only (design 15); this module only decides whether a file may go there.
"""

from __future__ import annotations

import base64
import binascii
import re

from reckon_sales_agent.conversations.errors import ChannelError

MAX_BYTES = 5 * 1024 * 1024
MAX_PER_MESSAGE = 3
# extension -> (canonical mime, signature check)
_TYPES = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "pdf": "application/pdf",
    "txt": "text/plain",
}
_BAD_SEGMENTS = {"php", "phtml", "exe", "js", "html", "htm", "svg", "sh", "bat", "cmd", "com", "jar", "vbs", "ps1", "dll",
                 "msi", "scr", "py", "pl", "cgi", "asp", "aspx", "jsp", "xml", "xhtml"}
_NAME_CHARS = re.compile(r"[^A-Za-z0-9._ \-()ঀ-৿]")


def clean_name(name: str) -> str:
    """A safe display name: no path, no control characters, at most 100 characters; never used as a path."""
    base = re.split(r"[\\/]", str(name or ""))[-1]
    base = _NAME_CHARS.sub("_", base).strip(" .")
    return base[:100]


def extension_mime(name: str) -> str:
    """The mime for an allowed file name. Raises ``ChannelError`` for other types and for double extensions like a.php.jpg."""
    cleaned = clean_name(name)
    parts = cleaned.lower().split(".")
    if len(parts) < 2 or not parts[0]:
        raise ChannelError("This file type cannot be sent. You can send JPG, PNG, WebP, PDF or text files.")
    if any(seg in _BAD_SEGMENTS for seg in parts[1:-1]) or parts[-1] in _BAD_SEGMENTS:
        raise ChannelError("This file type cannot be sent. You can send JPG, PNG, WebP, PDF or text files.")
    mime = _TYPES.get(parts[-1])
    if not mime:
        raise ChannelError("This file type cannot be sent. You can send JPG, PNG, WebP, PDF or text files.")
    return mime


def sniff(head: bytes) -> str | None:
    """The mime the first bytes prove, or None."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def looks_like_text(data: bytes) -> bool:
    sample = data[:8192]
    if b"\x00" in sample:
        return False
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError as exc:
        cut_at_end = len(data) > len(sample) and exc.start >= len(sample) - 4  # a multi-byte letter cut by the sample
        if not cut_at_end:
            return False
    return not re.search(rb"<\s*(script|html|svg)", data[:4096], re.I)


def check_upload(name: str, claimed_mime: str, data: bytes) -> tuple[str, str]:
    """(clean name, mime) for a file that may be stored; else ``ChannelError`` with a plain reason."""
    if not data:
        raise ChannelError("This file is empty.")
    if len(data) > MAX_BYTES:
        raise ChannelError("This file is larger than 5 MB.")
    mime = extension_mime(name)
    if claimed_mime and claimed_mime.lower() != mime and not (claimed_mime.lower() == "image/jpg" and mime == "image/jpeg"):
        raise ChannelError("The file type does not match its name.")
    proven = sniff(data[:16])
    if mime == "text/plain":
        if proven is not None or not looks_like_text(data):
            raise ChannelError("The file does not look like a text file.")
    elif proven != mime:
        raise ChannelError("The file content does not match its type.")
    return clean_name(name), mime


def decode_data(data_b64: str) -> bytes:
    """Decode a base64 body with a hard size cap applied before decoding."""
    if not isinstance(data_b64, str) or len(data_b64) > (MAX_BYTES * 4) // 3 + 16:
        raise ChannelError("This file is larger than 5 MB.")
    try:
        return base64.b64decode(data_b64.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError, ValueError):
        raise ChannelError("The file could not be read.") from None
