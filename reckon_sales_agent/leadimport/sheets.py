"""Reading a Google Sheet the user shared by link (no Google sign-in, no stored token).

Only a sheet shared as "anyone with the link can view" can be read this way. The address is rebuilt from the sheet's key
and tab number, so the server only ever calls ``docs.google.com`` (and the Google download host it redirects to), never an
address the user typed. A sheet that is private answers with a web page, which is reported in plain words.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from reckon_sales_agent.campaigns import importer

SHEET_URL = re.compile(r"^https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{20,})(?:[/?#].*)?$")
GID = re.compile(r"[#&?]gid=(\d{1,12})")
ALLOWED_HOSTS = ("docs.google.com",)
ALLOWED_SUFFIXES = (".googleusercontent.com", ".google.com")
MAX_HOPS = 4
TIMEOUT = 20

NOT_A_SHEET = "That is not a Google Sheets link. Copy the address from the browser while the sheet is open."
NOT_SHARED = ("The sheet could not be read. Open it, choose Share, and set General access to "
              "'Anyone with the link' as Viewer, then try again.")


def parse_link(url: str) -> tuple[str, str]:
    """(sheet key, tab number) from a shared link, or raises ValueError."""
    text = str(url or "").strip()
    match = SHEET_URL.match(text)
    if not match:
        raise ValueError(NOT_A_SHEET)
    gid = GID.search(text)
    return match.group(1), gid.group(1) if gid else "0"


def export_url(sheet_id: str, gid: str = "0") -> str:
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


def host_allowed(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (host in ALLOWED_HOSTS or host.endswith(ALLOWED_SUFFIXES))


def fetch_csv(url: str, get=None) -> str:
    """The sheet's first (or linked) tab as CSV text. ``get`` is injectable for tests: get(url) -> response-like."""
    sheet_id, gid = parse_link(url)
    target = export_url(sheet_id, gid)
    if get is None:
        get = _get
    for _hop in range(MAX_HOPS + 1):
        if not host_allowed(target):
            raise ValueError(NOT_SHARED)
        response = get(target)
        status = getattr(response, "status_code", 0)
        if status in (301, 302, 303, 307, 308):
            target = response.headers.get("Location", "")
            continue
        if status != 200:
            raise ValueError(NOT_SHARED)
        kind = str(response.headers.get("Content-Type", "")).lower()
        if "html" in kind:
            raise ValueError(NOT_SHARED)
        text = response.text if hasattr(response, "text") else response.content.decode("utf-8", "replace")
        if len(text) > importer.MAX_CHARS:
            raise ValueError("The sheet is too large. Split it into parts of 20,000 rows or fewer.")
        return text
    raise ValueError(NOT_SHARED)


def _get(url: str):
    import requests

    response = requests.get(url, timeout=TIMEOUT, allow_redirects=False, stream=True,
                            headers={"User-Agent": "ReckonSalesAgent-Import/1.0"})
    body = response.raw.read(importer.MAX_CHARS + 1, decode_content=True) if response.status_code == 200 else b""
    response.close()

    class _Reply:
        status_code = response.status_code
        headers = response.headers
        text = body.decode("utf-8-sig", "replace")

    return _Reply
