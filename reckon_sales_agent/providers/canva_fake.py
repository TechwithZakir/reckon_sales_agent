"""Deterministic in-memory Canva (RSA-802). Stdlib only. For sandbox smoke runs (``rsa_media_allow_fake``) and tests.

Designs, exports and failures are injectable. The PNG is a real, tiny, valid file. Nothing here touches the network.
"""

from __future__ import annotations

import itertools
import struct
import zlib

from reckon_sales_agent.contracts.errors import ProviderRejected
from reckon_sales_agent.providers.canva import EXPORT_MESSAGES, CanvaNotFound


def tiny_png(width: int = 320, height: int = 320, colour: tuple[int, int, int] = (30, 120, 200)) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    row = b"\x00" + bytes(colour) * width
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * height)) + chunk(b"IEND", b""))


def tiny_mp4() -> bytes:
    return b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 64


class FakeCanvaClient:
    """Implements ``CanvaClient``. ``fail_next[method]`` holds exceptions raised by the next calls to that method."""

    def __init__(self, polls_before_ready: int = 0, lenient: bool = False):
        self.lenient = lenient          # sandbox: ids made by another worker process are accepted
        self._ids = itertools.count(1)
        self.assets: dict[str, dict] = {}
        self.designs: dict[str, dict] = {}
        self.exports: dict[str, dict] = {}
        self.fail_next: dict[str, list[Exception]] = {}
        self.export_error: str = ""             # e.g. "license_required": the next export job ends failed
        self.polls_before_ready = polls_before_ready
        self.export_bytes: dict[str, bytes] = {}   # fmt -> bytes; defaults are tiny valid files
        self.calls: list[tuple] = []
        self.tokens_seen: list[str] = []

    def _maybe_fail(self, name: str):
        if self.fail_next.get(name):
            raise self.fail_next[name].pop(0)

    def upload_asset(self, token, name, data, mime_type):
        self.calls.append(("upload_asset", name, len(data)))
        self.tokens_seen.append(token)
        self._maybe_fail("upload_asset")
        asset_id = f"asset{next(self._ids):05d}"
        self.assets[asset_id] = {"name": name, "size": len(data), "mime": mime_type}
        return asset_id

    def create_design(self, token, asset_id, title):
        self.calls.append(("create_design", asset_id, title))
        self.tokens_seen.append(token)
        self._maybe_fail("create_design")
        if asset_id not in self.assets:
            raise ProviderRejected("Canva did not accept the request.", "asset unknown")
        design_id = f"design{next(self._ids):05d}"
        self.designs[design_id] = {"title": title, "asset": asset_id, "version": 1}
        return design_id, f"https://www.canva.com/design/{design_id}/edit?v=1"

    def get_design(self, token, design_id):
        self.calls.append(("get_design", design_id))
        self.tokens_seen.append(token)
        self._maybe_fail("get_design")
        design = self.designs.get(design_id)
        if design is None and self.lenient:
            design = self.designs.setdefault(design_id, {"title": "Fake design", "asset": "", "version": 1})
        if design is None:
            raise CanvaNotFound("Canva could not find that item.", "design_not_found")
        design["version"] += 1
        return {"id": design_id, "title": design["title"], "view_url": "",
                "edit_url": f"https://www.canva.com/design/{design_id}/edit?v={design['version']}",
                "aspect": "horizontal"}

    def start_export(self, token, design_id, fmt):
        self.calls.append(("start_export", design_id, fmt))
        self.tokens_seen.append(token)
        self._maybe_fail("start_export")
        if design_id not in self.designs and not self.lenient:
            raise CanvaNotFound("Canva could not find that item.", "design_not_found")
        job_id = f"export{fmt}{next(self._ids):05d}"
        self.exports[job_id] = {"design": design_id, "fmt": fmt, "polls": 0, "error": self.export_error}
        self.export_error = ""
        return job_id

    def get_export(self, token, job_id):
        self.calls.append(("get_export", job_id))
        self.tokens_seen.append(token)
        self._maybe_fail("get_export")
        job = self.exports.get(job_id)
        if job is None and self.lenient and job_id.startswith("export"):
            fmt = job_id[6:9] if job_id[6:9] in ("png", "jpg", "mp4") else "png"
            job = self.exports.setdefault(job_id, {"design": "", "fmt": fmt, "polls": 0, "error": ""})
        if job is None:
            raise CanvaNotFound("Canva could not find that item.", "not_found")
        job["polls"] += 1
        if job["polls"] <= self.polls_before_ready:
            return {"status": "in_progress", "urls": [], "error_code": "", "message": ""}
        if job["error"]:
            return {"status": "failed", "urls": [], "error_code": job["error"],
                    "message": EXPORT_MESSAGES.get(job["error"], EXPORT_MESSAGES["internal_failure"])}
        return {"status": "success", "urls": [f"https://export-download.canva.com/{job_id}.{job['fmt']}"],
                "error_code": "", "message": ""}

    def account_label(self, token):
        return "Fake Canva user"

    def download(self, url):
        self.calls.append(("download", url))
        self._maybe_fail("download")
        fmt = url.rsplit(".", 1)[-1]
        data = self.export_bytes.get(fmt) or (tiny_mp4() if fmt == "mp4" else tiny_png())
        return data, {"png": "image/png", "jpg": "image/jpeg", "mp4": "video/mp4"}.get(fmt, "application/octet-stream")


class FakeCanvaAuth:
    """Stands in for ``CanvaAuth`` in sandbox runs with ``rsa_media_allow_fake`` and no Canva client id."""

    def __init__(self, scopes, clock=None, redirect_uri: str = ""):
        import time
        self.scopes, self.clock, self.redirect_uri = tuple(scopes), clock or time.time, redirect_uri

    def authorization_url(self, state, code_verifier):
        """With a redirect address the fake sign-in goes straight back to this site's own callback, so the whole connect
        flow can be clicked through in a browser. Without one it is the old inert address (never used by a real tenant)."""
        from urllib.parse import urlencode
        if self.redirect_uri:
            return f"{self.redirect_uri}?{urlencode({'code': 'fake-code', 'state': state})}"
        return f"https://www.canva.com/api/oauth/authorize?fake=1&state={state}"

    def exchange_code(self, code, code_verifier):
        from reckon_sales_agent.storage.schema import TokenSet
        return TokenSet("fake-access", "fake-refresh", self.clock() + 14400, self.scopes)

    def refresh(self, tokens):
        from reckon_sales_agent.storage.schema import TokenSet
        return TokenSet("fake-access", "fake-refresh", self.clock() + 14400, tokens.scopes, tokens.account)

    def revoke(self, token):
        return None
