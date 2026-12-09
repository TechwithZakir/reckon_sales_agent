"""Provider, model registry and usage contracts (ADR-005)."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class ProviderCapability(str, Enum):
    LLM = "llm"
    VISION = "vision"
    IMAGE = "image"
    VIDEO = "video"
    TTS = "tts"
    STT = "stt"
    SEARCH = "search"
    EMBEDDING = "embedding"


class PriceTier(BaseModel):
    effective_from: date
    unit: str
    price: float
    currency: str = "USD"


class ModelSpec(BaseModel):
    provider: str
    model: str
    display_name: str
    capabilities: list[ProviderCapability]
    input_modalities: list[str] = Field(default_factory=list)
    output_modalities: list[str] = Field(default_factory=list)
    context_limit: int | None = None
    structured_output: bool = False
    availability: str = "available"
    region: str | None = None
    pricing: list[PriceTier] = Field(default_factory=list)
    retention_policy: str = ""
    tenant_allowlist: list[str] = Field(default_factory=list)


class UsageRecord(BaseModel):
    tenant_id: str
    execution_id: str | None = None
    job_id: str | None = None
    provider: str
    model: str
    category: Literal["llm_in", "llm_out", "image", "video_sec", "tts_char", "stt_sec", "search", "canva", "drive"]
    quantity: float
    unit: str
    cost: float = 0.0
    currency: str = "USD"
    at: datetime | None = None


class CostEstimate(BaseModel):
    amount: float
    currency: str = "USD"
    basis: str = ""
