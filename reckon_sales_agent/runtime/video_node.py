"""Video Agent node (action ``generate_video``): writes a storyboard through ``VideoService.create_storyboard``.

The agent stops at storyboard review. It never calls ``approve_storyboard`` (that releases the scene spend and belongs to
a person), never retries a scene and never publishes. The result always says ``review_status = needs_review`` and holds
ids and plain numbers only: no media, Drive ids, tokens or addresses.

The job is started with a key built from the task id, so a retried or resumed step cannot make a second storyboard.
This module imports no Frappe and does not import ``nodes`` at module level (``nodes`` will import this module).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from reckon_sales_agent.contracts import AgentExecutionInput
from reckon_sales_agent.contracts.video import MAX_TOTAL_SECONDS, VideoRequest, VideoService

REVIEW_STATUS = "needs_review"
WAITING_NOTE = "The video plan is waiting for a person to check and approve it before any money is spent."


class VideoInput(BaseModel):
    """What a plan step may say about a video. References to records only, never files or secrets."""
    model_config = ConfigDict(extra="forbid")
    brief: str = Field(min_length=3, max_length=4000)
    language: Literal["English", "Bangla"] = "English"
    aspect_ratio: Literal["9:16", "16:9", "1:1", "4:5"] = "9:16"
    target_seconds: float = Field(default=15.0, ge=5.0, le=MAX_TOTAL_SECONDS)
    with_voiceover: bool = True
    with_subtitles: bool = True
    reference_asset_ids: list[str] = Field(default_factory=list, max_length=6)
    provider_tier: Literal["economy", "standard", "premium"] = "standard"
    campaign: str | None = Field(default=None, max_length=140)


def _default_service() -> VideoService:
    from reckon_sales_agent.api_v1_video import default_video_service

    return default_video_service()


def run_generate_video(inp: AgentExecutionInput, service_factory: Callable[[], VideoService] | None = None) -> dict:
    """Create the storyboard and return a small summary. Called by the graph node after policy and the guard."""
    data = VideoInput(**inp.input_data)
    request = VideoRequest(
        campaign=data.campaign or inp.campaign_id, brief=data.brief, language=data.language,
        aspect_ratio=data.aspect_ratio, target_seconds=data.target_seconds, with_voiceover=data.with_voiceover,
        with_subtitles=data.with_subtitles, reference_asset_ids=data.reference_asset_ids,
        provider_tier=data.provider_tier, budget_limit=inp.budget_limit, idempotency_key=f"agent:{inp.task_id}"[:64])
    ref = (service_factory or _default_service)().create_storyboard(inp.tenant_id, inp.user_id, request)
    output: dict[str, Any] = {
        "job_id": ref.job_id, "job_status": ref.status, "estimated_cost": ref.estimated_cost,
        "review_status": REVIEW_STATUS,   # always: a person approves the plan, then the finished video
        "approval_required": True,
    }
    return {"output": output, "warnings": [WAITING_NOTE]}


def build_video_node(control, service_factory: Callable[[], VideoService] | None = None):
    """The graph node for the Video agent: the shared agent node with the video runner plugged in."""
    from dataclasses import replace

    from reckon_sales_agent.runtime.nodes import make_agent_node

    runners = dict(control.runners)
    runners["generate_video"] = lambda inp: run_generate_video(inp, service_factory)
    return make_agent_node("Media", replace(control, runners=runners))
