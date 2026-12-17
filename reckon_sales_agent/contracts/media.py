"""Media Studio service contract (docs/architecture/contracts.md section 12). Lead-owned; no Frappe imports."""

from __future__ import annotations

from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

AssetType = Literal["image", "carousel", "video"]
ApprovalStatus = Literal["draft", "pending_approval", "approved", "rejected"]
JobStatus = Literal["queued", "generating", "quality_check", "needs_review", "uploading", "completed", "failed",
                    "cancelled"]


class MediaGenerationRequest(BaseModel):
    campaign: str | None = None
    brief: str = Field(min_length=3, max_length=4000)
    asset_type: AssetType = "image"
    language: Literal["English", "Bangla"] = "English"
    aspect_ratio: Literal["1:1", "4:5", "9:16", "16:9", "1.91:1"] = "1:1"
    reference_asset_ids: list[str] = Field(default_factory=list)  # Media Asset names of this Company
    provider_tier: Literal["economy", "standard", "premium"] = "standard"
    budget_limit: float | None = None
    idempotency_key: str | None = None
    # The agent execution's trace id, so one id follows the run into its media job (observability). Optional.
    trace_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.-]{1,64}$")


class MediaJobRef(BaseModel):
    job_id: str
    status: JobStatus
    estimated_cost: float = 0.0
    approval_required: bool = True
    trace_id: str


class MediaAssetView(BaseModel):
    """What the UI may show. Never carries media bytes, tokens or signed URLs; the Drive id is the reference."""
    name: str
    asset_type: AssetType
    campaign: str | None = None
    filename: str
    mime_type: str
    drive_file_id: str
    revision: int = 1
    approval_status: ApprovalStatus = "draft"
    quality_notes: list[str] = Field(default_factory=list)
    created_by: str
    created_at: str
    extra: dict[str, Any] = Field(default_factory=dict)


class MediaService(Protocol):
    """Implemented in reckon_sales_agent/media/service.py (Lane A). The company argument comes from the server session."""

    def create_generation(self, company: str, user: str, request: MediaGenerationRequest) -> MediaJobRef: ...

    def get_job(self, company: str, user: str, job_id: str) -> dict: ...

    def cancel_job(self, company: str, user: str, job_id: str) -> MediaJobRef: ...

    def list_assets(self, company: str, user: str, campaign: str | None = None, approval_status: str | None = None,
                    limit: int = 50) -> list[MediaAssetView]: ...

    def get_asset(self, company: str, user: str, asset: str) -> MediaAssetView: ...

    def decide_approval(self, company: str, user: str, asset: str, revision: int, decision: Literal["approve", "reject"],
                        comment: str = "") -> MediaAssetView: ...

    def open_asset(self, company: str, user: str, asset: str) -> Any:
        """Stream the file from the customer's Drive (never stored locally); permission checked first."""
