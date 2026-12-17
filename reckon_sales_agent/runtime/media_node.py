"""Media Agent node (action ``generate_media``): starts a Media Studio job through ``MediaService.create_generation``.

How it fits the runtime: ``nodes.make_agent_node`` already asks ``policy.decide`` first, rechecks permission, budget and
kill switch through ``control.guard``, retries only retryable typed errors and turns every failure into a plain-language
``AgentExecutionResult``. This module supplies the two things that node needs for media: the input model
(``MediaInput``) and the runner (``run_generate_media``). ``build_media_node`` returns the finished graph node.

Rules kept here:
  * Nothing in the result or in state holds media bytes, Drive ids, tokens or addresses: only the job id and a status.
  * Generation never publishes. The result always says ``review_status = needs_review``; the service creates every asset
    as waiting for approval, and publishing is a separate policy action that needs a person.
  * The job is started with a key built from the task id, so a retried or resumed step cannot make a second job.
  * This module imports no Frappe and does not import ``nodes`` at module level (``nodes`` imports this module).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from reckon_sales_agent.contracts import AgentExecutionInput, MediaGenerationRequest, MediaService

REVIEW_STATUS = "needs_review"
WAITING_NOTE = "The result is waiting for a person to approve it before it can be used."


class MediaInput(BaseModel):
    """What a plan step may say about media. References to records only, never files or secrets."""
    model_config = ConfigDict(extra="forbid")
    brief: str = Field(min_length=3, max_length=4000)
    asset_type: Literal["image", "carousel"] = "image"
    language: Literal["English", "Bangla"] = "English"
    aspect_ratio: Literal["1:1", "4:5", "9:16", "16:9", "1.91:1"] = "1:1"
    reference_asset_ids: list[str] = Field(default_factory=list, max_length=6)
    provider_tier: Literal["economy", "standard", "premium"] = "standard"
    campaign: str | None = Field(default=None, max_length=140)


def _default_service() -> MediaService:
    from reckon_sales_agent.api_v1_media import default_media_service

    return default_media_service()


def run_generate_media(inp: AgentExecutionInput, service_factory: Callable[[], MediaService] | None = None) -> dict:
    """Start the job and return a small summary. Called by the graph node after policy and the revalidation guard."""
    data = MediaInput(**inp.input_data)
    request = MediaGenerationRequest(
        campaign=data.campaign or inp.campaign_id, brief=data.brief, asset_type=data.asset_type,
        language=data.language, aspect_ratio=data.aspect_ratio, reference_asset_ids=data.reference_asset_ids,
        provider_tier=data.provider_tier, budget_limit=inp.budget_limit,
        idempotency_key=f"agent:{inp.task_id}"[:64], trace_id=inp.trace_id or None)
    ref = (service_factory or _default_service)().create_generation(inp.tenant_id, inp.user_id, request)
    output: dict[str, Any] = {
        "job_id": ref.job_id, "job_status": ref.status, "estimated_cost": ref.estimated_cost,
        "review_status": REVIEW_STATUS,   # always: a person approves before anything is used or published
        "approval_required": True,
    }
    return {"output": output, "warnings": [WAITING_NOTE]}


def build_media_node(control, service_factory: Callable[[], MediaService] | None = None):
    """The graph node for the Media agent: the shared agent node with the media runner plugged in."""
    from dataclasses import replace

    from reckon_sales_agent.runtime.nodes import make_agent_node

    runners = dict(control.runners)
    runners["generate_media"] = lambda inp: run_generate_media(inp, service_factory)
    return make_agent_node("Media", replace(control, runners=runners))
