"""The business's logo: checked, cleaned and saved to the Company's own Google Drive (no Frappe here).

A logo is accepted by what is in it, not by its name: a real PNG, JPEG or WebP, within size and pixel limits (never
SVG, which can carry scripts). It is redrawn as a plain PNG, which drops hidden data and is a type both the picture and
the video steps can read. The bytes pass through a temporary file that is removed at once.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import uuid

from reckon_sales_agent.contracts.errors import StorageNotConnected, ValidationFailed
from reckon_sales_agent.media import imaging
from reckon_sales_agent.media.quality import sniff
from reckon_sales_agent.storage.schema import PURPOSE_BRAND

MAX_LOGO_BYTES = 5 * 1024 * 1024        # the same limit the video step applies
MIN_SIDE, MAX_SIDE = 16, 4096
STORED_SIDE = 2048
NOT_A_PICTURE = "Please choose a PNG, JPEG or WebP picture of your logo."


def decode_upload(value: str) -> bytes:
    """The bytes of a file the page read as a data address (``data:...;base64,...``) or as plain base64."""
    text = str(value or "")
    if text.startswith("data:"):
        text = text.partition(",")[2]
    if not text:
        raise ValidationFailed("Choose a logo file first.", "empty upload")
    if len(text) > MAX_LOGO_BYTES * 4 // 3 + 8:
        raise ValidationFailed("The logo file is larger than 5 MB.", "upload too large")
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise ValidationFailed(NOT_A_PICTURE, "bad base64") from None


def clean_logo(data: bytes) -> bytes:
    """A safe PNG of the logo, or ValidationFailed in plain words."""
    if not data or len(data) > MAX_LOGO_BYTES:
        raise ValidationFailed("The logo file is empty or larger than 5 MB.", "logo size")
    try:
        _mime, width, height = sniff(data)
    except ValidationFailed:
        raise ValidationFailed(NOT_A_PICTURE, "not png, jpeg or webp") from None
    if not (MIN_SIDE <= width <= MAX_SIDE and MIN_SIDE <= height <= MAX_SIDE):
        raise ValidationFailed("The logo must be between 16 and 4096 pixels wide and tall.", f"logo {width}x{height}")
    image = imaging._open(data).convert("RGBA")
    image.thumbnail((STORED_SIDE, STORED_SIDE))
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    if out.tell() > MAX_LOGO_BYTES:
        raise ValidationFailed("The logo file is larger than 5 MB.", "logo size after cleaning")
    return out.getvalue()


def save_logo(company: str, data: bytes, storage, workspaces) -> str:
    """Put the logo in the Company's Drive (Brand Assets) and return its Drive file id."""
    if storage.connection_status(company) != "connected":
        raise StorageNotConnected("Connect your Google Drive first. Your logo is saved there.", "drive not connected",
                                  code="storage_not_connected")
    clean = clean_logo(data)
    digest = hashlib.sha256(clean).hexdigest()
    job = "logo-" + uuid.uuid4().hex[:24]
    try:
        path = workspaces.write(job, f"logo-{digest[:12]}.png", [clean])
        folder = storage.ensure_folder(company, PURPOSE_BRAND)
        return storage.upload(company, str(path), folder, f"logo:{digest[:40]}", "image/png", digest).file_id
    finally:
        workspaces.release(job)
