"""Canva integration contract (docs/architecture/contracts.md section 14, docs/architecture/canva-gate.md).
Lead-owned; no Frappe imports."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field

CANVA_SCOPES = ("design:content:read", "design:content:write", "design:meta:read", "asset:write", "profile:read")
ExportFormat = Literal["png", "jpg", "mp4"]
CanvaConnectionState = Literal["not_connected", "connected", "needs_reconnect"]
DesignStatus = Literal["open", "exporting", "exported", "failed", "expired"]


class CanvaConnectionView(BaseModel):
    """What the UI may show. Never carries tokens."""
    state: CanvaConnectionState = "not_connected"
    account_label: str = ""
    plan_hint: str = ""          # plain words only if Canva tells us; never guessed


class CanvaDesignView(BaseModel):
    name: str                    # Canva Design DocType name
    source_asset: str            # Media Asset
    source_revision: int
    canva_design_id: str
    edit_url: str = ""           # fresh link from get_edit_link only; may be empty
    status: DesignStatus = "open"
    created_at: str = ""


class CanvaClient(Protocol):
    """One adapter (providers/canva.py). Methods take a per-Company access token supplied by the service, never stored here."""
    def upload_asset(self, token: str, name: str, data: bytes, mime_type: str) -> str: ...      # canva asset id
    def create_design(self, token: str, asset_id: str, title: str) -> tuple[str, str]: ...      # design id, edit_url
    def get_design(self, token: str, design_id: str) -> dict: ...                                # includes fresh urls
    def start_export(self, token: str, design_id: str, fmt: str) -> str: ...                     # export job id
    def get_export(self, token: str, job_id: str) -> dict: ...                                   # status, urls
    def download(self, url: str) -> tuple[bytes, str]: ...                                       # bytes, mime type (size-capped)


class CanvaService(Protocol):
    """Implemented in reckon_sales_agent/media/canva/service.py (Lane A). Company comes from the server session."""
    def connection_status(self, company: str, user: str) -> CanvaConnectionView: ...
    def start_oauth(self, company: str, user: str) -> str: ...                                   # authorization URL
    def finish_oauth(self, state: str, code: str) -> CanvaConnectionView: ...
    def disconnect(self, company: str, user: str) -> CanvaConnectionView: ...
    def edit_in_canva(self, company: str, user: str, asset: str, revision: int) -> CanvaDesignView: ...
    def get_edit_link(self, company: str, user: str, design: str) -> CanvaDesignView: ...       # refreshed link
    def bring_back(self, company: str, user: str, design: str, fmt: ExportFormat = "png") -> dict: ...
    def list_designs(self, company: str, user: str, asset: str | None = None) -> list[CanvaDesignView]: ...


class CanvaSettings(BaseModel):
    client_id_key: str = "rsa_canva_client_id"
    client_secret_key: str = "rsa_canva_client_secret"
    max_download_bytes: int = Field(default=200 * 1024 * 1024, gt=0)
