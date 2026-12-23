"""Supervisor plan building (design 4.1: "understand intent, select the workflow, create execution plans").

A plain campaign objective goes in; an ordered task plan comes out. Pure: no Frappe, no LangGraph, no model call, so
every decision is unit-tested. The output is exactly what ``nodes.validate_plan`` accepts, so a plan built here can be
sent to ``api_v1_agents.create_execution`` unchanged.

    research -> content -> media -> approval (launch) -> send -> analytics

Rules this builder keeps:
  * Customer-facing steps (``launch_campaign``, ``send_approved_message``) are always in the plan after the content and
    the creatives, and always stop for a person: ``nodes`` asks ``policy.decide`` and the approval fingerprint.
  * Canva is never a step. Editing in Canva is user-driven from the Media Studio; an agent only starts a creative and
    stops at "needs review".
  * Creatives that need a campaign (images, carousels, video) are planned before the approval step, so the person
    approves the launch with the creative already waiting for review.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from reckon_sales_agent.runtime.nodes import validate_plan

Creatives = Literal["none", "image", "carousel", "video", "image_and_video"]

WORKFLOW_STEPS = ("research", "content", "media", "approval", "send", "analytics")
MAX_PROSPECTS = 8  # one research step each; the plan holds at most 20 tasks


class CampaignObjective(BaseModel):
    """What a person says they want. Record names and short text only: no contact data, no secrets."""
    model_config = ConfigDict(extra="forbid")
    objective: str = Field(min_length=3, max_length=500)
    campaign_id: str | None = Field(default=None, max_length=140)
    prospects: list[str] = Field(default_factory=list, max_length=MAX_PROSPECTS)
    research_market: bool | None = None       # None: yes when no prospects were named
    draft_steps: int = Field(default=3, ge=1, le=10)
    creatives: Creatives = "none"
    creative_brief: str | None = Field(default=None, min_length=3, max_length=4000)
    language: Literal["English", "Bangla"] = "English"
    aspect_ratio: Literal["1:1", "4:5", "9:16", "16:9", "1.91:1"] = "1:1"
    provider_tier: Literal["economy", "standard", "premium"] = "standard"
    launch: bool = True                        # stop for a person to approve the launch
    send: bool = False                         # then send the messages a person approved
    send_limit: int = Field(default=50, ge=1, le=500)
    analyze_days: int = Field(default=30, ge=1, le=365)


def _video_aspect(aspect_ratio: str) -> str:
    return aspect_ratio if aspect_ratio in ("9:16", "16:9", "1:1", "4:5") else "9:16"


def build_plan(objective: CampaignObjective | dict) -> list[dict]:
    """Ordered, validated task plan for ``objective``. Raises ValueError with a plain-language message."""
    obj = objective if isinstance(objective, CampaignObjective) else CampaignObjective(**objective)
    campaign = obj.campaign_id
    tasks: list[dict] = []

    # 1. research
    do_market = obj.research_market if obj.research_market is not None else not obj.prospects
    if do_market:
        tasks.append({"action": "research_market"})
    for prospect in obj.prospects:
        tasks.append({"action": "research_company", "input_data": {"prospect": prospect}})

    # 2. content: the campaign's message sequence
    if campaign:
        tasks.append({"action": "generate_draft", "input_data": {"campaign": campaign, "steps": obj.draft_steps}})

    # 3. media: creatives start and then wait for a person to review them
    brief = obj.creative_brief or obj.objective
    if obj.creatives in ("image", "carousel", "image_and_video"):
        tasks.append({"action": "generate_media", "input_data": {
            "brief": brief, "asset_type": "carousel" if obj.creatives == "carousel" else "image",
            "language": obj.language, "aspect_ratio": obj.aspect_ratio, "provider_tier": obj.provider_tier,
            **({"campaign": campaign} if campaign else {})}})
    if obj.creatives in ("video", "image_and_video"):
        tasks.append({"action": "generate_video", "input_data": {
            "brief": brief, "language": obj.language, "aspect_ratio": _video_aspect(obj.aspect_ratio),
            "provider_tier": obj.provider_tier, **({"campaign": campaign} if campaign else {})}})

    # 4. approval and 5. send: always last before analytics, always gated
    if obj.launch or obj.send:
        if not campaign:
            raise ValueError("Choose or create the campaign first: launching and sending need a campaign.")
    if obj.launch:
        tasks.append({"action": "launch_campaign", "input_data": {"campaign": campaign}, "requires_review": True})
    if obj.send:
        tasks.append({"action": "send_approved_message",
                      "input_data": {"campaign": campaign, "limit": obj.send_limit}, "requires_review": True})

    # 6. analytics
    if campaign:
        tasks.append({"action": "analyze_campaign", "input_data": {"campaign": campaign, "days": obj.analyze_days}})
    if not tasks:
        raise ValueError("The objective needs research, a campaign or a creative to plan any work.")
    return validate_plan(tasks)


def plan_stages(plan: list[dict]) -> list[str]:
    """Which of the six workflow stages a plan covers, in order (for the preview shown before a run starts)."""
    stage_of = {"research_market": "research", "research_company": "research", "generate_draft": "content",
                "draft_campaign": "content", "draft_replies": "content", "generate_media": "media",
                "generate_video": "media", "launch_campaign": "approval", "send_approved_message": "send",
                "analyze_campaign": "analytics"}
    seen = {stage_of[t["action"]] for t in plan if t["action"] in stage_of}
    return [s for s in WORKFLOW_STEPS if s in seen]
