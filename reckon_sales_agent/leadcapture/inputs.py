"""Cleaning and validating what the extension sends (pure). Everything from the client is untrusted."""

from __future__ import annotations

import ipaddress
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .errors import bad_request

_TAGS = re.compile(r"<[^>]*>")
_PLACE_ID = re.compile(r"^[A-Za-z0-9_-]{8,300}$")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s.]{2,}$")
TRACKING_EXACT = frozenset({"gclid", "gclsrc", "dclid", "fbclid", "msclkid", "yclid", "mc_cid", "mc_eid", "igshid", "ref",
                            "ref_src", "referrer", "_ga", "_gl", "wbraid", "gbraid", "srsltid", "si", "trk", "sca_esv", "ved",
                            "ei", "sxsrf", "sourceid", "oq", "gs_lcrp", "uact", "gs_lp"})
LOCAL_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".invalid")


def clean_text(value, limit: int) -> str:
    """Plain text: tags and control characters removed, white space collapsed, cut to ``limit``. Non-text becomes ''."""
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFC", value)
    text = _TAGS.sub(" ", text)
    text = "".join(ch if (ch in "\n\t" or unicodedata.category(ch)[0] != "C") else " " for ch in text)
    return " ".join(text.split())[:limit]


def _public_host(host: str) -> bool:
    host = host.strip(".").lower()
    if not host or host == "localhost" or host.endswith(LOCAL_SUFFIXES) or "." not in host and ":" not in host:
        return False
    try:
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return True
    return address.is_global


def clean_url(value, limit: int = 1000, *, strip_tracking: bool = False, label: str = "web address") -> str:
    """A safe http(s) address or '' when empty. Raises a plain 400 when it is present but not usable.

    No user name or password, a public host (never localhost or a private address), no control characters.
    """
    if value in (None, ""):
        return ""
    if not isinstance(value, str):
        raise bad_request(f"The {label} is not valid.")
    text = value.strip()
    if not text:
        return ""
    if len(text) > 2000 or any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in text):
        raise bad_request(f"The {label} is not valid.")
    try:
        parts = urlsplit(text)
        host = parts.hostname or ""
        parts.port  # noqa: B018 - raises ValueError for a bad port
    except ValueError:
        raise bad_request(f"The {label} is not valid.") from None
    if parts.scheme not in ("http", "https") or parts.username or parts.password or not _public_host(host):
        raise bad_request(f"The {label} is not valid.")
    if strip_tracking:
        text = strip_tracking_params(text)
        if len(text) > limit:  # a long map address: keep the part that names the place, drop the data blob
            text = strip_tracking_params(urlunsplit((parts.scheme, parts.netloc, parts.path.split("/data=")[0], "", "")))
    if len(text) > limit:
        raise bad_request(f"The {label} is too long.")
    return text


def strip_tracking_params(url: str) -> str:
    """The address without tracking parameters and without the fragment (the path is kept: it names the place)."""
    parts = urlsplit(url)
    keep = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if k.lower() not in TRACKING_EXACT and not k.lower().startswith(("utm_", "mc_", "hsa_", "pk_"))]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(keep), ""))


def clean_email(value) -> str:
    text = clean_text(value, 254).lower()
    if not text:
        return ""
    if not _EMAIL.match(text):
        raise bad_request("The email address is not valid.")
    return text


def clean_phone(value) -> str:
    text = clean_text(value, 40)
    if text and not re.search(r"\d{6,}", re.sub(r"[\s().-]", "", text)):
        raise bad_request("The phone number is not valid.")
    return text


def clean_place_id(value) -> str:
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or not _PLACE_ID.match(value.strip()):
        raise bad_request("The place ID is not valid.")
    return value.strip()


def clean_tags(value, *, max_tags: int = 10, max_len: int = 40) -> list[str]:
    if value in (None, ""):
        return []
    if not isinstance(value, (list, tuple)):
        raise bad_request("Tags must be a list.")
    out: list[str] = []
    for item in value[: max_tags * 3]:
        tag = clean_text(item, max_len).lower()
        if tag and tag not in out:
            out.append(tag)
    return out[:max_tags]


def clean_float(value, low: float, high: float, label: str):
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise bad_request(f"The {label} is not a number.") from None
    if not low <= number <= high or number != number:
        raise bad_request(f"The {label} is out of range.")
    return number


def clean_region(value) -> str | None:
    text = clean_text(value, 10).upper()
    return text if re.fullmatch(r"[A-Z]{2}", text) else None


def clean_label(value) -> str:
    text = clean_text(value, 60)
    if not text:
        raise bad_request("Give this connection a name, for example the name of your laptop.")
    return text
