"""Agent execution contract. tenant_id is the Frappe Company name, resolved on the server."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from reckon_sales_agent.contracts.providers import UsageRecord


class EvidenceItem(BaseModel):
    source_url: str | None = None
    summary: str
    retrieved_at: datetime | None = None
    verified: bool = False  # unverified claims must be marked as such


class AgentExecutionInput(BaseModel):
    tenant_id: str
    user_id: str
    execution_id: str
    task_id: str
    campaign_id: str | None = None
    objective: str
    input_data: dict[str, Any] = Field(default_factory=dict)  # references to Frappe records; never secrets
    budget_limit: float | None = None
    approval_required: bool = True
    trace_id: str


class AgentExecutionResult(BaseModel):
    task_id: str
    status: Literal["completed", "needs_approval", "blocked", "failed"]
    output: dict[str, Any] = Field(default_factory=dict)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    usage: list[UsageRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    requires_approval: bool = False
    trace_id: str
