"""Shared typed contracts (docs/architecture/contracts.md). Pydantic only: no Frappe imports. Lead-owned."""

from reckon_sales_agent.contracts.agents import (
    AgentExecutionInput,
    AgentExecutionResult,
    EvidenceItem,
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
from reckon_sales_agent.contracts.providers import (
    CostEstimate,
    ModelSpec,
    PriceTier,
    ProviderCapability,
    UsageRecord,
)

__all__ = [
    "AgentExecutionInput", "AgentExecutionResult", "EvidenceItem",
    "SalesAgentError", "PermissionDenied", "BudgetExceeded", "ApprovalRequired", "ProviderUnavailable",
    "ProviderRejected", "StorageNotConnected", "StorageUploadFailed", "ValidationFailed", "Cancelled", "Timeout",
    "ModelSpec", "PriceTier", "ProviderCapability", "UsageRecord", "CostEstimate",
]
