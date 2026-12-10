"""Shared typed contracts (docs/architecture/contracts.md). Pydantic only: no Frappe imports. Lead-owned."""

from reckon_sales_agent.contracts.agents import (
    AgentExecutionInput,
    AgentExecutionResult,
    EvidenceItem,
)
from reckon_sales_agent.contracts.canva import (
    CANVA_SCOPES,
    CanvaClient,
    CanvaConnectionView,
    CanvaDesignView,
    CanvaService,
    CanvaSettings,
)
from reckon_sales_agent.contracts.errors import (
    ApprovalRequired,
    BudgetExceeded,
    Cancelled,
    PermissionDenied,
    ProviderRejected,
    ProviderUnavailable,
    SalesAgentError,
    StorageNotConnected,
    StorageUploadFailed,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.contracts.media import (
    MediaAssetView,
    MediaGenerationRequest,
    MediaJobRef,
    MediaService,
)
from reckon_sales_agent.contracts.providers import (
    CostEstimate,
    ModelSpec,
    PriceTier,
    ProviderCapability,
    UsageRecord,
)
from reckon_sales_agent.contracts.video import (
    Scene,
    Storyboard,
    STTProvider,
    TTSProvider,
    VideoJobRef,
    VideoProvider,
    VideoRequest,
    VideoService,
)

__all__ = [
    "AgentExecutionInput", "AgentExecutionResult", "EvidenceItem",
    "SalesAgentError", "PermissionDenied", "BudgetExceeded", "ApprovalRequired", "ProviderUnavailable",
    "ProviderRejected", "StorageNotConnected", "StorageUploadFailed", "ValidationFailed", "Cancelled", "Timeout",
    "CANVA_SCOPES", "CanvaClient", "CanvaConnectionView", "CanvaDesignView", "CanvaService", "CanvaSettings",
    "MediaAssetView", "MediaGenerationRequest", "MediaJobRef", "MediaService",
    "STTProvider", "Scene", "Storyboard", "TTSProvider", "VideoJobRef", "VideoProvider", "VideoRequest",
    "VideoService",
    "ModelSpec", "PriceTier", "ProviderCapability", "UsageRecord", "CostEstimate",
]
