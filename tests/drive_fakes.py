"""In-memory fakes for the Drive tests: a Drive, repos, a nonce store. No Google SDK, no Frappe."""

from __future__ import annotations

import itertools

from reckon_sales_agent.storage.credentials import CredentialManager
from reckon_sales_agent.storage.ports import ConnectionRecord
from reckon_sales_agent.storage.schema import FOLDER_MIME, DriveRef, JobSnapshot, TokenSet
from reckon_sales_agent.storage.service import DriveStorageService


class FakeResp:
    def __init__(self, status):
        self.status = status


class FakeHttpError(Exception):
    """Looks like googleapiclient.errors.HttpError to the classifier."""

    def __init__(self, status, content=""):
        super().__init__(f"HttpError {status}")
        self.resp, self.content = FakeResp(status), content.encode()


class RefreshError(Exception):
    """Same class name as google.auth.exceptions.RefreshError."""


_IDS = itertools.count(1)


class FakeDrive:
    def __init__(self, owner="acme"):
        self.files, self.data, self.ids = {}, {}, _IDS
        self.upload_calls = 0
        self.fail_upload: list[Exception] = []
        self.fail_download: list[Exception] = []
        self.corrupt = False
        self.trashed_ids: list[str] = []

    def _new(self, meta, content=b""):
        meta["id"] = f"fileid{next(self.ids):06d}"
        self.files[meta["id"]], self.data[meta["id"]] = meta, content
        return dict(meta)

    def add_foreign(self, props=None, name="x"):
        return self._new({"name": name, "mimeType": "image/png", "appProperties": props or {}, "parents": ["p"]})["id"]

    def create_folder(self, name, parent_id, app_properties):
        return self._new({"name": name, "mimeType": FOLDER_MIME, "parents": [parent_id] if parent_id else [],
                          "appProperties": dict(app_properties)})

    def get(self, file_id):
        if file_id not in self.files:
            raise FakeHttpError(404, "notFound")
        return dict(self.files[file_id])

    def find(self, parent_id, name=None, app_properties=None, folders_only=False):
        out = []
        for meta in self.files.values():
            if parent_id not in meta.get("parents", []) or meta.get("trashed"):
                continue
            if name is not None and meta["name"] != name:
                continue
            if folders_only and meta["mimeType"] != FOLDER_MIME:
                continue
            if any(meta.get("appProperties", {}).get(k) != v for k, v in (app_properties or {}).items()):
                continue
            out.append(dict(meta))
        return out

    def upload(self, local_path, name, parent_id, mime, app_properties):
        self.upload_calls += 1
        if self.fail_upload:
            raise self.fail_upload.pop(0)
        with open(local_path, "rb") as handle:
            content = handle.read()
        return self._new({"name": name, "mimeType": mime, "parents": [parent_id], "size": str(len(content)),
                          "appProperties": dict(app_properties)}, content)

    def download(self, file_id):
        if self.fail_download:
            raise self.fail_download.pop(0)
        content = self.data[file_id]
        if self.corrupt:
            content = content[:-1] + b"?"
        for index in range(0, len(content), 4):
            yield content[index:index + 4]

    def trash(self, file_id):
        self.files[file_id]["trashed"] = True
        self.trashed_ids.append(file_id)

    def set_properties(self, file_id, app_properties):
        self.files[file_id]["appProperties"] = dict(app_properties)
        self.property_writes = getattr(self, "property_writes", 0) + 1
        return dict(self.files[file_id])

    def storage_quota(self):
        return getattr(self, "quota", {"usage": "2048", "limit": "16106127360"})

    def about_user(self):
        return "owner@example.com"


class MemConnections:
    def __init__(self):
        self.rows: dict[str, ConnectionRecord] = {}
        self.errors: dict[str, str] = {}

    def get(self, company):
        return self.rows.get(company)

    def save_tokens(self, company, tokens, connected_by):
        old = self.rows.get(company)
        self.rows[company] = ConnectionRecord(company, "Connected", tokens, old.root_folder_id if old else "",
                                              old.root_folder_name if old else "")

    def update_access(self, company, tokens):
        self.rows[company].tokens = tokens

    def set_status(self, company, status, error=""):
        self.rows[company].status = status
        self.errors[company] = error

    def touch_verified(self, company):
        self.verified = getattr(self, "verified", []) + [company]

    def set_root(self, company, folder_id, name):
        self.rows[company].root_folder_id, self.rows[company].root_folder_name = folder_id, name

    def clear(self, company):
        self.rows[company].tokens = None
        self.rows[company].status = "Revoked"


class MemFolders:
    def __init__(self):
        self.rows: dict[tuple, DriveRef] = {}
        self.parents: dict[tuple, str] = {}

    def get(self, company, purpose, campaign_id):
        return self.rows.get((company, purpose, campaign_id))

    def save(self, company, ref, parent_id):
        self.rows[(company, ref.purpose, ref.campaign_id)] = ref
        self.parents[(company, ref.folder_id)] = parent_id

    def delete(self, company, folder_id):
        for key in [k for k, v in self.rows.items() if k[0] == company and v.folder_id == folder_id]:
            del self.rows[key]

    def delete_all(self, company):
        for key in [k for k in self.rows if k[0] == company]:
            del self.rows[key]

    def owns(self, company, folder_id):
        return any(k[0] == company and v.folder_id == folder_id for k, v in self.rows.items())


class MemNonces:
    def __init__(self):
        self.rows = {}

    def put(self, nonce, payload, ttl_seconds):
        self.rows[nonce] = payload

    def pop(self, nonce):
        return self.rows.pop(nonce, None)


class MemJobs:
    def __init__(self):
        self.rows: dict[str, JobSnapshot] = {}
        self.saves: list[str] = []

    def load(self, name):
        return self.rows.get(name)

    def save(self, job):
        self.rows[job.name] = job
        self.saves.append(job.status)


class Clock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def make_world(companies=("acme",), refresher=None, drives=None, clock=None):
    """A service wired to fakes. One FakeDrive per company, picked by the access token."""
    clock = clock or Clock()
    connections, folders = MemConnections(), MemFolders()
    drives = drives or {c: FakeDrive(c) for c in companies}
    for company in companies:
        connections.rows[company] = ConnectionRecord(
            company, "Connected", TokenSet(f"access-{company}", f"refresh-{company}", clock.now + 3600,
                                           ("https://www.googleapis.com/auth/drive.file",), f"{company}@x.com"))
    credentials = CredentialManager(connections, refresher or (lambda t: t), clock)
    service = DriveStorageService(connections, folders, credentials,
                                  lambda tokens: drives[tokens.access_token.split("-", 1)[1].split("!")[0]],
                                  sleep=lambda s: None)
    return service, connections, folders, drives, clock
