"""Canva Connect adapter (RSA-802). ``requests`` only; no Canva SDK exists or is needed.

Every call has a timeout, never follows a redirect on its own, never sends a token to a download host, and never logs a
token, a secret, a signed URL or a response body. Fields are read only in the documented shape; a missing field is an
error (``ProviderRejected``), never a guess. Docs: docs/architecture/canva-gate.md and
https://www.canva.dev/docs/apps/rest-apis/ (the "Connect" pages moved there; re-read 2026-12-13).
Verified 2026-12-13: profile is GET /v1/users/me/profile -> {"profile": {"display_name"}}; export job statuses
in_progress/success/failed, error codes license_required/approval_required/internal_failure, urls valid 24 h; a 429 body
has code ``too_many_requests`` and NO Retry-After header is documented (a header is used if present, else 30 s);
asset upload needs Asset-Upload-Metadata {"name_base64"} (50 chars) and polling needs ``asset:read``; create design
``type`` is optional (``type_and_asset`` assumed). Download hosts are only exemplified (export-download.canva.com), so
the allow-list stays ``.canva.com`` plus ``rsa_canva_download_hosts`` from site config.
"""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import socket
import time
from collections.abc import Callable
from urllib.parse import urlencode, urljoin, urlparse

from reckon_sales_agent.contracts.canva import CanvaSettings
from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    SalesAgentError,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.storage.schema import TokenSet

API_BASE = "https://api.canva.com/rest/v1"
AUTHORIZE_URL = "https://www.canva.com/api/oauth/authorize"
TOKEN_URL = f"{API_BASE}/oauth/token"
REVOKE_URL = f"{API_BASE}/oauth/revoke"
CONNECT_TIMEOUT, READ_TIMEOUT = 5, 30
DOWNLOAD_READ_TIMEOUT = 60
MAX_UPLOAD_BYTES = 50 * 1024 * 1024        # Canva: images under 50 MB
MAX_NAME_CHARS = 50                        # Asset-Upload-Metadata name: 1 to 50 characters
MAX_TITLE_CHARS = 255
MAX_REDIRECTS = 3
ALLOWED_DOWNLOAD_SUFFIXES = (".canva.com",)   # docs only show export-download.canva.com as an example; extend by site config
MAX_RETRY_AFTER = 120

EXPORT_MESSAGES = {
    "license_required": "This design uses Canva items that need a paid licence, so Canva could not export it. "
                        "Remove those items or buy the licence in Canva, then try again.",
    "approval_required": "Canva needs someone to approve this design before it can be exported. Ask the approver in "
                         "Canva, then try again.",
    "internal_failure": "Canva could not export this design right now. Please try again in a few minutes.",
}
UPLOAD_MESSAGES = {
    "file_too_big": "This picture is too large for Canva (the limit is 50 MB).",
    "import_failed": "Canva could not read this picture.",
    "fetch_failed": "Canva could not read this picture.",
}


class CanvaError(SalesAgentError):
    code = "canva_error"


class CanvaRateLimited(ProviderUnavailable):          # retryable
    code = "canva_rate_limited"

    def __init__(self, message_for_user: str, detail: str = "", retry_after: float = 30.0):
        super().__init__(message_for_user, detail)
        self.retry_after = retry_after


class CanvaNeedsReconnect(SalesAgentError):
    code = "canva_reconnect"


class CanvaNotFound(ProviderRejected):
    code = "canva_not_found"


class CanvaExportFailed(ProviderRejected):
    code = "canva_export_failed"


RECONNECT_MESSAGE = "Canva needs to be connected again. Open the Canva settings and choose Reconnect."


# --------------------------------------------------------------------------- download guard (SSRF)

def _ip_is_public(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value.split("%")[0])
    except ValueError:
        return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                                 or ip.is_private or ip.is_unspecified)


def _resolve(host: str) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]


def check_download_url(url: str, extra_hosts: tuple[str, ...] = (), resolver: Callable[[str], list[str]] = _resolve) -> str:
    """Return the URL when it is safe to fetch, else raise ``ValidationFailed``. https only, an allowed Canva host, no
    credentials in the URL, no IP literal, and every address the host resolves to must be public."""
    refused = ValidationFailed("The file from Canva could not be downloaded safely.", "download url refused",
                               code="canva_download_refused")
    try:
        parts = urlparse(url)
        host = (parts.hostname or "").lower().rstrip(".")
        port = parts.port
    except ValueError:
        raise refused from None
    if parts.scheme != "https" or not host or parts.username or parts.password or port not in (None, 443):
        raise refused
    try:
        ipaddress.ip_address(host)
        raise refused                                 # IP literal
    except ValueError:
        pass
    allowed = ALLOWED_DOWNLOAD_SUFFIXES + tuple(h.lower() for h in extra_hosts if h)
    if not any(host == s.lstrip(".") or host.endswith(s if s.startswith(".") else "." + s) for s in allowed):
        raise refused
    try:
        addresses = resolver(host)
    except OSError:
        raise ProviderUnavailable("Canva could not be reached. Please try again.", "dns failure") from None
    if not addresses or not all(_ip_is_public(a) for a in addresses):
        raise refused
    return url


# --------------------------------------------------------------------------- the HTTP adapter

class HttpCanvaClient:
    """``CanvaClient`` over Canva Connect. ``http`` is the ``requests`` module (or a stand-in with ``request``)."""

    def __init__(self, http=None, settings: CanvaSettings | None = None, *, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, resolver: Callable[[str], list[str]] = _resolve,
                 extra_download_hosts: tuple[str, ...] = (), upload_wait_seconds: float = 60.0):
        if http is None:
            import requests as http  # noqa: PLC0415 - imported lazily so unit tests need no network stack
        self.http, self.settings = http, settings or CanvaSettings()
        self.sleep, self.clock, self.resolver = sleep, clock, resolver
        self.extra_hosts, self.upload_wait = tuple(extra_download_hosts), upload_wait_seconds

    # -- plumbing ------------------------------------------------------------------------------------------
    def _send(self, method: str, url: str, **kwargs):
        kwargs.setdefault("timeout", (CONNECT_TIMEOUT, READ_TIMEOUT))
        kwargs["allow_redirects"] = False
        try:
            return self.http.request(method, url, **kwargs)
        except Exception as exc:  # noqa: BLE001 - classified by name, message dropped (may hold a URL)
            name = type(exc).__name__
            if "Timeout" in name:
                raise Timeout("Canva took too long to answer. Please try again.", name) from None
            raise ProviderUnavailable("Canva could not be reached. Please try again.", name) from None

    @staticmethod
    def _error_code(resp) -> str:
        try:
            body = resp.json()
            code = body.get("code") if isinstance(body, dict) else ""
            return str(code or "")[:60]
        except Exception:  # noqa: BLE001
            return ""

    def _raise_for(self, resp, what: str) -> None:
        status, code = int(resp.status_code), self._error_code(resp)
        detail = f"{what} http {status} {code}".strip()
        if status == 429:
            try:
                wait = float(resp.headers.get("Retry-After", ""))
            except (TypeError, ValueError, AttributeError):
                wait = 30.0
            raise CanvaRateLimited("Canva is busy right now. Please try again in a minute.", detail,
                                   max(1.0, min(wait, MAX_RETRY_AFTER)))
        if status == 401 or code in ("invalid_access_token", "unauthorized_user", "invalid_grant"):
            raise CanvaNeedsReconnect(RECONNECT_MESSAGE, detail, code="canva_reconnect")
        if status == 404 or code.endswith("not_found"):
            raise CanvaNotFound("Canva could not find that item.", detail)
        if status >= 500:
            raise ProviderUnavailable("Canva had a problem. Please try again shortly.", detail)
        if status == 403 and code == "license_required":
            raise CanvaExportFailed(EXPORT_MESSAGES["license_required"], detail, code="license_required")
        raise ProviderRejected("Canva did not accept the request.", detail)

    def _json(self, method: str, url: str, token: str, what: str, **kwargs) -> dict:
        headers = dict(kwargs.pop("headers", {}))
        headers["Authorization"] = f"Bearer {token}"
        resp = self._send(method, url, headers=headers, **kwargs)
        if int(resp.status_code) >= 300:
            self._raise_for(resp, what)
        try:
            body = resp.json()
        except Exception:  # noqa: BLE001
            body = None
        if not isinstance(body, dict):
            raise ProviderRejected("Canva sent an answer we could not read.", f"{what}: body not an object")
        return body

    @staticmethod
    def _need(obj, *path):
        """Read ``obj[path[0]][path[1]]...``; a missing or empty field is an error, never a default."""
        cur = obj
        for key in path:
            if not isinstance(cur, dict) or key not in cur or cur[key] in (None, ""):
                raise ProviderRejected("Canva sent an answer we could not read.", f"missing {'.'.join(path)}")
            cur = cur[key]
        return cur

    # -- CanvaClient ---------------------------------------------------------------------------------------
    def upload_asset(self, token: str, name: str, data: bytes, mime_type: str) -> str:
        if not data or len(data) > MAX_UPLOAD_BYTES:
            raise ValidationFailed(UPLOAD_MESSAGES["file_too_big"], "upload size", code="canva_file_too_big")
        label = (name or "Picture").strip()[:MAX_NAME_CHARS] or "Picture"
        meta = json.dumps({"name_base64": base64.b64encode(label.encode("utf-8")).decode("ascii")})
        body = self._json("POST", f"{API_BASE}/asset-uploads", token, "asset upload",
                          headers={"Content-Type": "application/octet-stream", "Asset-Upload-Metadata": meta}, data=data)
        deadline, delay = self.clock() + self.upload_wait, 1.0
        while True:
            job = self._need(body, "job")
            status = self._need(job, "status")
            if status == "success":
                return str(self._need(job, "asset", "id"))
            if status == "failed":
                code = str((job.get("error") or {}).get("code") or "")
                raise ProviderRejected(UPLOAD_MESSAGES.get(code, "Canva could not accept this picture."),
                                       f"asset upload failed {code}", code="canva_upload_failed")
            if status != "in_progress":
                raise ProviderRejected("Canva sent an answer we could not read.", "asset upload status unknown")
            if self.clock() >= deadline:
                raise Timeout("Canva is still processing the picture. Please try again.", "asset upload wait")
            self.sleep(delay)
            delay = min(delay * 1.5, 5.0)
            job_id = str(self._need(job, "id"))
            body = self._json("GET", f"{API_BASE}/asset-uploads/{job_id}", token, "asset upload poll")

    def create_design(self, token: str, asset_id: str, title: str) -> tuple[str, str]:
        payload = {"type": "type_and_asset", "asset_id": asset_id,
                   "title": ((title or "").strip() or "Picture from Reckon")[:MAX_TITLE_CHARS]}
        body = self._json("POST", f"{API_BASE}/designs", token, "create design",
                          headers={"Content-Type": "application/json"}, data=json.dumps(payload))
        design = self._need(body, "design")
        return str(self._need(design, "id")), str(self._need(design, "urls", "edit_url"))

    def get_design(self, token: str, design_id: str) -> dict:
        body = self._json("GET", f"{API_BASE}/designs/{_safe_id(design_id)}", token, "get design")
        design = self._need(body, "design")
        out = {"id": str(self._need(design, "id")), "edit_url": str(self._need(design, "urls", "edit_url")),
               "view_url": str((design.get("urls") or {}).get("view_url") or ""), "title": str(design.get("title") or "")}
        thumb = design.get("thumbnail") or {}
        if isinstance(thumb.get("width"), int) and isinstance(thumb.get("height"), int) and thumb["height"] > 0:
            out["aspect"] = "vertical" if thumb["height"] > thumb["width"] else "horizontal"
        return out

    def start_export(self, token: str, design_id: str, fmt: str) -> str:
        if fmt == "png":
            kind = {"type": "png", "lossless": True}
        elif fmt == "jpg":
            kind = {"type": "jpg", "quality": 90}
        elif fmt == "mp4":
            try:
                aspect = self.get_design(token, design_id).get("aspect")
            except CanvaRateLimited:
                raise
            except (ProviderRejected, ProviderUnavailable, Timeout):
                aspect = ""
            kind = {"type": "mp4", "quality": "vertical_1080p" if aspect == "vertical" else "horizontal_1080p"}
        else:
            raise ValidationFailed("That file type is not available.", f"format {fmt!r}")
        body = self._json("POST", f"{API_BASE}/exports", token, "start export",
                          headers={"Content-Type": "application/json"},
                          data=json.dumps({"design_id": _safe_id(design_id), "format": kind}))
        return str(self._need(body, "job", "id"))

    def get_export(self, token: str, job_id: str) -> dict:
        body = self._json("GET", f"{API_BASE}/exports/{_safe_id(job_id)}", token, "get export")
        job = self._need(body, "job")
        status = self._need(job, "status")
        if status == "in_progress":
            return {"status": "in_progress", "urls": [], "error_code": "", "message": ""}
        if status == "success":
            urls = job.get("urls")
            if not isinstance(urls, list) or not urls or not all(isinstance(u, str) and u for u in urls):
                raise ProviderRejected("Canva sent an answer we could not read.", "export success without urls")
            return {"status": "success", "urls": list(urls), "error_code": "", "message": ""}
        if status == "failed":
            code = str((job.get("error") or {}).get("code") or "internal_failure")
            return {"status": "failed", "urls": [], "error_code": code,
                    "message": EXPORT_MESSAGES.get(code, EXPORT_MESSAGES["internal_failure"])}
        raise ProviderRejected("Canva sent an answer we could not read.", "export status unknown")

    def account_label(self, token: str) -> str:
        """Display name of the connected person (documented: GET /v1/users/me/profile -> profile.display_name). Best effort."""
        try:
            body = self._json("GET", f"{API_BASE}/users/me/profile", token, "profile")
            return str(((body.get("profile") or {}).get("display_name")) or "")[:120]
        except SalesAgentError:
            return ""

    def download(self, url: str) -> tuple[bytes, str]:
        """Size-capped, redirect-checked download from a Canva host. No credentials are sent."""
        cap = self.settings.max_download_bytes
        current = check_download_url(url, self.extra_hosts, self.resolver)
        for _hop in range(MAX_REDIRECTS + 1):
            resp = self._send("GET", current, stream=True, timeout=(CONNECT_TIMEOUT, DOWNLOAD_READ_TIMEOUT))
            try:
                status = int(resp.status_code)
                if 300 <= status < 400:
                    target = resp.headers.get("Location", "")
                    if not target:
                        raise ProviderRejected("The file from Canva could not be downloaded.", "redirect without location")
                    current = check_download_url(urljoin(current, target), self.extra_hosts, self.resolver)
                    continue
                if status >= 400:
                    self._raise_for(resp, "download")
                declared = resp.headers.get("Content-Length", "")
                if declared.isdigit() and int(declared) > cap:
                    raise ValidationFailed("The file from Canva is too large.", "content-length over cap",
                                           code="canva_too_large")
                chunks, total = [], 0
                for chunk in resp.iter_content(chunk_size=64 * 1024):
                    total += len(chunk)
                    if total > cap:
                        raise ValidationFailed("The file from Canva is too large.", "stream over cap", code="canva_too_large")
                    chunks.append(chunk)
                mime = (resp.headers.get("Content-Type", "") or "").split(";")[0].strip().lower()
                return b"".join(chunks), mime
            finally:
                close = getattr(resp, "close", None)
                if close:
                    close()
        raise ValidationFailed("The file from Canva could not be downloaded safely.", "too many redirects",
                               code="canva_download_refused")


def _safe_id(value: str) -> str:
    text = str(value or "")
    if not text or len(text) > 128 or not all(c.isalnum() or c in "-_" for c in text):
        raise ValidationFailed("That Canva item cannot be used.", "id invalid")
    return text


# --------------------------------------------------------------------------- OAuth calls (PKCE, Basic client auth)

def code_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode().rstrip("=")


class CanvaAuth:
    """Authorization URL, code exchange, rotating refresh and revoke. Secrets stay in this object."""

    def __init__(self, client_id: str, client_secret: str, redirect_uri: str, scopes: tuple[str, ...], http=None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time):
        if http is None:
            import requests as http  # noqa: PLC0415
        self.client_id, self._secret, self.redirect_uri, self.scopes = client_id, client_secret, redirect_uri, scopes
        self.http, self.clock = http, clock
        self._client = HttpCanvaClient(http, sleep=sleep)

    def authorization_url(self, state: str, code_verifier: str) -> str:
        query = urlencode({"response_type": "code", "client_id": self.client_id, "redirect_uri": self.redirect_uri,
                           "scope": " ".join(self.scopes), "state": state, "code_challenge": code_challenge(code_verifier),
                           "code_challenge_method": "S256"})
        return f"{AUTHORIZE_URL}?{query}"

    def _basic(self) -> str:
        return "Basic " + base64.b64encode(f"{self.client_id}:{self._secret}".encode()).decode("ascii")

    def _token_call(self, url: str, form: dict, what: str):
        resp = self._client._send("POST", url, headers={"Authorization": self._basic(),
                                  "Content-Type": "application/x-www-form-urlencoded"}, data=urlencode(form))
        if int(resp.status_code) >= 300:
            self._client._raise_for(resp, what)
        return resp

    def _tokens(self, resp, previous_refresh: str = "") -> TokenSet:
        try:
            body = resp.json()
        except Exception:  # noqa: BLE001
            body = None
        if not isinstance(body, dict):
            raise ProviderRejected("Canva sent an answer we could not read.", "token body not an object")
        access = self._client._need(body, "access_token")
        expires_in = body.get("expires_in")
        if isinstance(expires_in, bool) or not isinstance(expires_in, (int, float)) or expires_in <= 0:
            raise ProviderRejected("Canva sent an answer we could not read.", "token expires_in missing")
        raw_scope = body.get("scope")
        # Scopes come only from the token response JSON. A missing field means "none proven", never "all granted".
        scopes = tuple(raw_scope.split()) if isinstance(raw_scope, str) else ()
        return TokenSet(str(access), str(body.get("refresh_token") or ""), self.clock() + float(expires_in), scopes)

    def exchange_code(self, code: str, code_verifier: str) -> TokenSet:
        resp = self._token_call(TOKEN_URL, {"grant_type": "authorization_code", "code": code,
                                            "code_verifier": code_verifier, "redirect_uri": self.redirect_uri},
                                "token exchange")
        return self._tokens(resp)

    def refresh(self, tokens: TokenSet) -> TokenSet:
        """One use of a single-use refresh token. The caller must persist the new refresh token before using anything."""
        resp = self._token_call(TOKEN_URL, {"grant_type": "refresh_token", "refresh_token": tokens.refresh_token},
                                "token refresh")
        fresh = self._tokens(resp)
        if not fresh.refresh_token:
            raise ProviderRejected("Canva did not return a new sign-in key.", "refresh response without refresh_token")
        fresh.account = tokens.account
        if not fresh.scopes:
            fresh.scopes = tokens.scopes          # refresh may omit scope; keep what was verified at connect time
        return fresh

    def revoke(self, token: str) -> None:
        self._token_call(REVOKE_URL, {"token": token}, "revoke")


def build_client(conf_get: Callable[[str], str], settings: CanvaSettings | None = None) -> HttpCanvaClient:
    extra = tuple(h.strip() for h in str(conf_get("rsa_canva_download_hosts") or "").split(",") if h.strip())
    return HttpCanvaClient(settings=settings, extra_download_hosts=extra)
