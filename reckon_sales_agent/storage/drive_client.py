"""The only module that imports the Google SDK (``googleapiclient``, ``google.oauth2``, ``google_auth_oauthlib``).

A thin wrapper: tokens come in as ``TokenSet``, results go out as plain dicts, SDK errors propagate unchanged and
are classified by ``drive_errors``. Business code and tests depend on the ``DriveApi`` shape, so tests pass a fake.
Nothing here logs a token or a signed URL.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Iterator
from typing import Protocol

from reckon_sales_agent.storage.schema import DRIVE_SCOPE, FOLDER_MIME, TokenSet

CHUNK = 1024 * 1024
RESUMABLE_OVER = 5 * 1024 * 1024
FIELDS = "id,name,mimeType,size,parents,trashed,appProperties,md5Checksum,capabilities(canAddChildren,canEdit)"


class DriveApi(Protocol):
    """What the storage services need from Drive."""
    def create_folder(self, name: str, parent_id: str | None, app_properties: dict) -> dict: ...
    def get(self, file_id: str) -> dict: ...
    def find(self, parent_id: str, name: str | None = None, app_properties: dict | None = None,
             folders_only: bool = False) -> list[dict]: ...
    def upload(self, local_path: str, name: str, parent_id: str, mime: str, app_properties: dict) -> dict: ...
    def download(self, file_id: str) -> Iterator[bytes]: ...
    def trash(self, file_id: str) -> None: ...
    def set_properties(self, file_id: str, app_properties: dict) -> dict: ...
    def about_user(self) -> str: ...
    def storage_quota(self) -> dict: ...


def _q(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


class GoogleDriveApi:
    """Drive v3 over an authorised service."""

    def __init__(self, service):
        self._svc = service

    def create_folder(self, name, parent_id, app_properties):
        body = {"name": name, "mimeType": FOLDER_MIME, "appProperties": app_properties}
        if parent_id:
            body["parents"] = [parent_id]
        return self._svc.files().create(body=body, fields=FIELDS).execute()

    def get(self, file_id):
        return self._svc.files().get(fileId=file_id, fields=FIELDS).execute()

    def find(self, parent_id, name=None, app_properties=None, folders_only=False):
        parts = [f"'{_q(parent_id)}' in parents", "trashed = false"]
        if name is not None:
            parts.append(f"name = '{_q(name)}'")
        if folders_only:
            parts.append(f"mimeType = '{FOLDER_MIME}'")
        for key, value in (app_properties or {}).items():
            parts.append(f"appProperties has {{ key='{_q(key)}' and value='{_q(str(value))}' }}")
        result = self._svc.files().list(q=" and ".join(parts), fields=f"files({FIELDS})", pageSize=50,
                                        spaces="drive").execute()
        return result.get("files", [])

    def upload(self, local_path, name, parent_id, mime, app_properties):
        import os

        from googleapiclient.http import MediaFileUpload
        size = os.path.getsize(local_path)
        media = MediaFileUpload(local_path, mimetype=mime, resumable=size > RESUMABLE_OVER, chunksize=CHUNK)
        request = self._svc.files().create(
            body={"name": name, "parents": [parent_id], "appProperties": app_properties}, media_body=media,
            fields=FIELDS)
        if not media.resumable():
            return request.execute()
        response = None
        while response is None:
            _status, response = request.next_chunk(num_retries=3)
        return response

    def download(self, file_id):
        import io

        from googleapiclient.http import MediaIoBaseDownload

        buffer = io.BytesIO()
        downloader = MediaIoBaseDownload(buffer, self._svc.files().get_media(fileId=file_id), chunksize=CHUNK)
        done = False
        while not done:
            _status, done = downloader.next_chunk(num_retries=3)
            yield _drain(buffer)

    def trash(self, file_id):
        self._svc.files().update(fileId=file_id, body={"trashed": True}).execute()

    def set_properties(self, file_id, app_properties):
        """Stamp app-private properties on a file or folder the person picked. Not visible in Drive, changes no sharing."""
        return self._svc.files().update(fileId=file_id, body={"appProperties": app_properties}, fields=FIELDS).execute()

    def storage_quota(self):
        """The account's Drive quota (``limit`` is absent for unlimited plans). Counts only; no file names."""
        return self._svc.about().get(fields="storageQuota(limit,usage,usageInDrive)").execute().get("storageQuota", {})

    def about_user(self):
        user = self._svc.about().get(fields="user(emailAddress,permissionId)").execute().get("user", {})
        return user.get("emailAddress") or user.get("permissionId") or ""


def _drain(buffer) -> bytes:
    data = buffer.getvalue()
    buffer.seek(0)
    buffer.truncate(0)
    return data


# --------------------------------------------------------------------------- factories (SDK entry points)


def _credentials(tokens: TokenSet, client_id: str, client_secret: str):
    from google.oauth2.credentials import Credentials

    return Credentials(token=tokens.access_token, refresh_token=tokens.refresh_token or None,
                       token_uri="https://oauth2.googleapis.com/token", client_id=client_id,
                       client_secret=client_secret, scopes=list(tokens.scopes) or [DRIVE_SCOPE])


def build_api(tokens: TokenSet, client_id: str, client_secret: str) -> GoogleDriveApi:
    from googleapiclient.discovery import build

    service = build("drive", "v3", credentials=_credentials(tokens, client_id, client_secret),
                    cache_discovery=False)
    return GoogleDriveApi(service)


def authorization_url(client_id: str, client_secret: str, redirect_uri: str, state: str,
                      code_verifier: str) -> str:
    from google_auth_oauthlib.flow import Flow

    flow = Flow.from_client_config(_client_config(client_id, client_secret), scopes=[DRIVE_SCOPE],
                                   redirect_uri=redirect_uri, state=state, code_verifier=code_verifier,
                                   autogenerate_code_verifier=False)
    url, _state = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="false")
    return url


def exchange_code(client_id: str, client_secret: str, redirect_uri: str, code: str, code_verifier: str) -> TokenSet:
    from google_auth_oauthlib.flow import Flow

    flow = Flow.from_client_config(_client_config(client_id, client_secret), scopes=None, redirect_uri=redirect_uri,
                                   code_verifier=code_verifier, autogenerate_code_verifier=False)
    flow.fetch_token(code=code)
    creds = flow.credentials
    expiry = creds.expiry.replace(tzinfo=__import__("datetime").timezone.utc).timestamp() if creds.expiry else 0.0
    # Google names the scopes it granted in the token response ("scope"). Credentials.scopes is empty when the flow was
    # built without scopes, so read the response itself; only one scope is ever requested (drive.file).
    granted = (flow.oauth2session.token or {}).get("scope") or creds.scopes or ()
    if isinstance(granted, str):
        granted = granted.split()
    return TokenSet(access_token=creds.token, refresh_token=creds.refresh_token or "", expires_at=expiry,
                    scopes=tuple(granted))


def refresh(tokens: TokenSet, client_id: str, client_secret: str) -> TokenSet:
    """A new access token. Raises ``google.auth.exceptions.RefreshError`` when the grant was revoked."""
    from google.auth.transport.requests import Request

    creds = _credentials(tokens, client_id, client_secret)
    creds.refresh(Request())
    expiry = creds.expiry.replace(tzinfo=__import__("datetime").timezone.utc).timestamp() if creds.expiry else \
        time.time() + 3000
    return TokenSet(access_token=creds.token, refresh_token=creds.refresh_token or tokens.refresh_token,
                    expires_at=expiry, scopes=tokens.scopes, account=tokens.account)


def revoke(token: str) -> None:
    """Best effort: tell Google to drop the grant. Failure is not fatal; the local tokens are deleted anyway."""
    import requests

    requests.post("https://oauth2.googleapis.com/revoke", params={"token": token}, timeout=10)


def _client_config(client_id: str, client_secret: str) -> dict:
    return {"web": {"client_id": client_id, "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token"}}


def sha256_of(chunks) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    for chunk in chunks:
        digest.update(chunk)
        size += len(chunk)
    return digest.hexdigest(), size
