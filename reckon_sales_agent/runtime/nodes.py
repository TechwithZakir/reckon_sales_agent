"""Graph nodes: thin adapters that wrap the existing agents through ``AgentExecutionInput`` / ``AgentExecutionResult``.

The agent modules keep their shape and behaviour. Every adapter:
  1. validates its input against a small per-action model (references to Frappe records, never secrets),
  2. asks ``agents/policy.py:decide`` first (approval is a permission boundary; nothing here can turn a
     "needs approval" or "blocked" into an "allow"),
  3. re-checks tenant, permission, entitlement, budget and kill switch through ``control.guard`` (``revalidate``),
  4. runs the agent, retrying only retryable typed errors a bounded number of times,
  5. returns a validated ``AgentExecutionResult``.
Nodes never call ``frappe.db.commit()``: the execution service owns transaction boundaries.
Frappe is imported lazily inside the default runners so this module loads (and is tested) without a bench.
"""

from __future__ import annotations

import contextvars
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from reckon_sales_agent.agents import policy
from reckon_sales_agent.agents.approvals import fingerprint
from reckon_sales_agent.contracts import (
    AgentExecutionInput,
    AgentExecutionResult,
    CostEstimate,
    EvidenceItem,
    PermissionDenied,
    SalesAgentError,
    UsageRecord,
)
from reckon_sales_agent.contracts.errors import RETRYABLE, Cancelled
from reckon_sales_agent.runtime.media_node import MediaInput, run_generate_media
from reckon_sales_agent.runtime.state import trim
from reckon_sales_agent.runtime.video_node import VideoInput, run_generate_video

MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 0.5


# --------------------------------------------------------------------------- per-action input models


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProspectInput(_Input):
    prospect: str = Field(min_length=1, max_length=140)


class CampaignDraftInput(_Input):
    campaign: str = Field(min_length=1, max_length=140)
    steps: int = Field(default=3, ge=1, le=10)


class AnalyticsInput(_Input):
    days: int = Field(default=30, ge=1, le=365)
    campaign: str | None = Field(default=None, max_length=140)


class NoInput(_Input):
    pass


class DiscoveryInput(_Input):
    """A pilot campaign drafted for one lead search (what the hourly autopilot passes as its step reference)."""
    discovery: str = Field(min_length=1, max_length=140)
    count: int = Field(default=0, ge=0, le=100000)
    with_email: int = Field(default=0, ge=0, le=100000)


class CampaignRefInput(_Input):
    campaign: str = Field(min_length=1, max_length=140)


class SendInput(_Input):
    campaign: str = Field(min_length=1, max_length=140)
    limit: int = Field(default=50, ge=1, le=500)


@dataclass(frozen=True)
class ActionSpec:
    agent: str
    policy_action: str       # key in agents/policy.MATRIX
    input_model: type[BaseModel]
    estimate: float = 0.0    # static per-run estimate in USD until the model registry prices calls (Phase 2)
    customer_facing: bool = False
    doer: str | None = None  # orchestrator.DOERS key, when the adapter reuses an autopilot step
    media: bool = False      # spends from the media budget: checked in addition to the AI quota
    guarded: bool = False    # also an autopilot step: claim it first so the same step is not done twice


ACTIONS: dict[str, ActionSpec] = {
    "research_company": ActionSpec("Research", "research_company", ProspectInput, 0.02),
    "research_market": ActionSpec("Research", "research_company", NoInput, 0.05, doer="research_market", guarded=True),
    "generate_draft": ActionSpec("Content", "generate_draft", CampaignDraftInput, 0.05),
    "draft_campaign": ActionSpec("Content", "generate_draft", DiscoveryInput, 0.05, doer="draft_campaign",
                                 guarded=True),
    "draft_replies": ActionSpec("Engagement", "generate_draft", NoInput, 0.03, doer="draft_replies", guarded=True),
    "analyze_campaign": ActionSpec("Analytics", "analyze_campaign", AnalyticsInput, 0.0),
    "generate_media": ActionSpec("Media", "generate_draft", MediaInput, 0.05, media=True),
    "generate_video": ActionSpec("Media", "generate_draft", VideoInput, 0.5, media=True),
    # Customer-facing: policy.decide says a person must approve (launch_campaign) or that only approved content may go
    # out (send_approved_message); the approval is bound to the campaign content and the exact messages (bindings.py).
    "launch_campaign": ActionSpec("Governance", "launch_campaign", CampaignRefInput, 0.0, customer_facing=True),
    "send_approved_message": ActionSpec("Engagement", "send_approved_message", SendInput, 0.0, customer_facing=True),
}
AGENT_NODES = {"Research": "research", "Content": "content", "Engagement": "engagement", "Analytics": "analytics",
               "Media": "media", "Governance": "governance"}
CUSTOMER_FACING_ACTIONS = frozenset(a for a, spec in ACTIONS.items() if spec.customer_facing)
MEDIA_ACTIONS = frozenset(a for a, spec in ACTIONS.items() if spec.media)

# Who approved the step being run now: set by the node around the runner, read by runners that record an approver.
APPROVER: contextvars.ContextVar[str | None] = contextvars.ContextVar("rsa_step_approver", default=None)


class TaskSpec(BaseModel):
    """One step of a plan as the API accepts it."""
    model_config = ConfigDict(extra="forbid")
    action: str
    input_data: dict[str, Any] = Field(default_factory=dict)
    requires_review: bool = False  # a person approves this step first, even where policy would allow it

    @property
    def agent(self) -> str:
        return ACTIONS[self.action].agent


def validate_plan(raw_tasks: list[dict]) -> list[dict]:
    """Normalise and validate a plan. Raises ValueError with a plain-language message."""
    if not raw_tasks:
        raise ValueError("Add at least one task.")
    if len(raw_tasks) > 20:
        raise ValueError("A run can have at most 20 tasks.")
    plan = []
    for index, raw in enumerate(raw_tasks):
        try:
            task = TaskSpec(**raw)
        except ValidationError as exc:
            raise ValueError(f"Task {index + 1} is not valid: {exc.errors()[0]['msg']}.") from None
        if task.action not in ACTIONS:
            raise ValueError(f"Task {index + 1}: the agents cannot do '{task.action}' yet.")
        try:
            data = ACTIONS[task.action].input_model(**task.input_data).model_dump(exclude_none=True)
        except ValidationError as exc:
            raise ValueError(f"Task {index + 1} is missing or has wrong details: {exc.errors()[0]['loc']}.") from None
        # A step that reaches customers always waits for a person, whatever the caller asked for.
        plan.append({"agent": task.agent, "action": task.action, "input_data": data,
                     "requires_review": task.requires_review or task.action in CUSTOMER_FACING_ACTIONS})
    return plan


def estimate_plan(plan: list[dict]) -> CostEstimate:
    return CostEstimate(amount=round(sum(ACTIONS[t["action"]].estimate for t in plan), 4), currency="USD",
                        basis="static per-action estimate")


def plan_needs_approval(plan: list[dict]) -> bool:
    """Whether any step will wait for a person (policy says so, or the caller asked for review)."""
    return any(t.get("requires_review") or policy.decide(ACTIONS[t["action"]].policy_action, {}).outcome
               != policy.ALLOW for t in plan)


# --------------------------------------------------------------------------- run-time control


@dataclass
class Control:
    """What the execution service lends the graph. Defaults make the graph usable in tests and notebooks."""
    tenant_id: str
    cancelled: Callable[[], bool] = lambda: False
    deadline: float | None = None                       # epoch seconds
    now: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    guard: Callable[[dict, ActionSpec], None] = lambda state, spec: None  # revalidate; raises SalesAgentError
    kill_switch: Callable[[], bool] = lambda: False
    heartbeat: Callable[[], None] = lambda: None
    runners: dict[str, Callable[[AgentExecutionInput], dict]] = field(default_factory=dict)
    bind: Callable[[dict, str], dict] = lambda task, tenant: {}  # extra facts an approval covers (bindings.py)
    claim: Callable[[str, str, dict, str], bool] = lambda tenant, step, ref, owner: True  # guard.py
    claim_done: Callable[[str, str, dict, str], None] = lambda tenant, step, ref, owner: None
    claim_release: Callable[[str, str, dict], None] = lambda tenant, step, ref: None


def approval_payload(task: dict, tenant_id: str, campaign_id: str | None, binding: dict | None = None) -> dict:
    """What a person approves: exactly this action on exactly these records, in this Company."""
    payload = {"tenant": tenant_id, "campaign": campaign_id, "action": task["action"], "input": task["input_data"]}
    if binding:  # listed only when there is one, so other actions keep the fingerprints they always had
        payload["bound"] = binding
    return payload


def run_with_retry(fn: Callable[[], Any], control: Control, attempts: int = MAX_ATTEMPTS):
    """Retry only retryable typed errors, with bounded exponential backoff. Anything else propagates at once."""
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except RETRYABLE:
            if attempt == attempts:
                raise
            if control.cancelled():
                raise Cancelled("The run was cancelled.") from None
            control.sleep(BACKOFF_SECONDS * (2 ** (attempt - 1)))


def _result(task_id, status, trace_id, *, output=None, warnings=None, requires_approval=False, evidence=None, usage=None):
    return AgentExecutionResult(task_id=task_id, status=status, output=output or {}, warnings=warnings or [],
                                requires_approval=requires_approval, trace_id=trace_id, evidence=evidence or [],
                                usage=usage or []).model_dump(mode="json")


def make_agent_node(agent: str, control: Control):
    """The graph node for one agent: runs the plan's current task if it belongs to this agent."""

    def node(state: dict) -> dict:
        tenant = state["tenant_id"]
        if tenant != control.tenant_id:  # defence in depth: state never crosses Companies
            return _stop(state, [], "This run's data belongs to another Company.")
        task = state["plan"][state["cursor"]]
        spec = ACTIONS[task["action"]]
        task_id = f"{state['execution_id']}:{state['cursor']}"
        results = list(state["agent_results"])

        try:
            binding = control.bind(task, tenant)
        except SalesAgentError as exc:
            results.append(_result(task_id, "blocked", state["trace_id"], warnings=[exc.message_for_user]))
            return _stop(state, results, exc.message_for_user)
        payload = approval_payload(task, tenant, state.get("campaign_id"), binding)
        fp = fingerprint(payload)
        approved = state.get("approval_status") == "approved"
        current = approved and state.get("approval_fingerprint") == fp
        if approved and not current:
            results.append(_result(task_id, "blocked", state["trace_id"],
                                   warnings=["The approval no longer matches this action."]))
            return _stop(state, results, "The approval no longer matches this action, so it was not run.")

        decision = policy.decide(spec.policy_action, {
            "approved": current, "approval_current": current, "kill_switch": control.kill_switch(),
            "within_limits": True, "channel_allows": False,
        })
        if decision.outcome == policy.BLOCKED or decision.outcome == policy.DEFER:
            results.append(_result(task_id, "blocked", state["trace_id"], warnings=[decision.reason]))
            return _stop(state, results, decision.reason)
        if decision.outcome == policy.NEEDS_APPROVAL or (task.get("requires_review") and not current):
            results.append(_result(task_id, "needs_approval", state["trace_id"], requires_approval=True,
                                   warnings=[decision.reason if decision.outcome == policy.NEEDS_APPROVAL
                                             else "A person asked to review this first."]))
            return {"agent_results": results, "approval_status": "pending", "approval_fingerprint": fp,
                    "active_agent": agent, "execution_status": "running"}

        try:
            control.guard(state, spec)  # revalidate: permission, entitlement, budget, kill switch
            control.heartbeat()
            inp = AgentExecutionInput(
                tenant_id=tenant, user_id=state["user_id"], execution_id=state["execution_id"], task_id=task_id,
                campaign_id=state.get("campaign_id"), objective=state["objective"], input_data=task["input_data"],
                budget_limit=state.get("budget_limit"), approval_required=bool(task.get("requires_review")),
                trace_id=state["trace_id"])
            runner = control.runners.get(task["action"]) or DEFAULT_RUNNERS[task["action"]]
            guarded = bool(spec.guarded and spec.doer)
            if guarded and not control.claim(tenant, spec.doer, task["input_data"], task_id):
                # The hourly autopilot (or another run) did or is doing this very step: never do it twice.
                output = {"output": {"skipped": True, "note": "This step was already done by another run."},
                          "warnings": ["This step was already done recently, so it was not repeated."]}
            else:
                approver = APPROVER.set(state.get("approved_by") if current else None)
                try:
                    output = run_with_retry(lambda: runner(inp), control)
                except BaseException:
                    if guarded:
                        control.claim_release(tenant, spec.doer, task["input_data"])
                    raise
                finally:
                    APPROVER.reset(approver)
                if guarded:
                    control.claim_done(tenant, spec.doer, task["input_data"], task_id)
            result = AgentExecutionResult(
                task_id=task_id, status="completed", output=_small(output.get("output", output)),
                evidence=[EvidenceItem(**e) for e in output.get("evidence", [])] if isinstance(output, dict) else [],
                warnings=list(output.get("warnings", [])) if isinstance(output, dict) else [],
                usage=[UsageRecord(**u) for u in output.get("usage", [])] if isinstance(output, dict) else [],
                trace_id=state["trace_id"])
        except Cancelled as exc:
            results.append(_result(task_id, "blocked", state["trace_id"], warnings=[exc.message_for_user]))
            return _stop(state, results, exc.message_for_user, status="cancelled")
        except PermissionDenied as exc:
            results.append(_result(task_id, "blocked", state["trace_id"], warnings=[exc.message_for_user]))
            return _stop(state, results, exc.message_for_user)
        except SalesAgentError as exc:
            results.append(_result(task_id, "failed", state["trace_id"], warnings=[exc.message_for_user]))
            return _stop(state, results, exc.message_for_user)
        except Exception:  # never leak internals or secrets into state
            results.append(_result(task_id, "failed", state["trace_id"],
                                   warnings=["The agent could not finish this step."]))
            return _stop(state, results, "The agent could not finish this step.")

        data = result.model_dump(mode="json")
        results.append(data)
        cost = sum(u.cost for u in result.usage)
        return {"agent_results": results, "evidence": [*state["evidence"], *data["evidence"]][:200],
                "actual_cost": float(state.get("actual_cost", 0)) + cost, "cursor": state["cursor"] + 1,
                "approval_status": "none", "approval_fingerprint": None, "approved_by": None, "active_agent": agent,
                "execution_status": "running"}

    node.__name__ = f"{agent.lower()}_node"
    return node


def _stop(state: dict, results: list, message: str, status: str = "failed") -> dict:
    return {"agent_results": results, "error": trim(message), "execution_status": status, "active_agent": None}


def _small(output: Any) -> dict:
    """Keep summaries only: counts and ids, short text."""
    if not isinstance(output, dict):
        return {"result": trim(output)}
    return {str(k)[:60]: (trim(v) if isinstance(v, str) else v) for k, v in list(output.items())[:50]
            if isinstance(v, (str, int, float, bool, type(None), list, dict))}


# --------------------------------------------------------------------------- default runners (lazy Frappe)


def _owned(doctype: str, name: str, company: str):
    """Load a record only if it belongs to ``company``; the same error for missing and foreign records."""
    import frappe

    owner = frappe.db.get_value(doctype, name, "company")
    if not owner or owner != company:
        raise PermissionDenied("You do not have access to that record.", detail=f"{doctype} {name}")
    return frappe.get_doc(doctype, name)


def _run_research_company(inp: AgentExecutionInput) -> dict:
    import frappe

    from reckon_sales_agent.research.runner import research_prospect
    from reckon_sales_agent.runtime.evidence import evidence_from_facts

    _owned("Sales Prospect", inp.input_data["prospect"], inp.tenant_id)
    report = research_prospect(inp.input_data["prospect"])
    facts, researched = [], None
    if report:  # the facts the research found become evidence items, each with its source or marked unverified
        facts = frappe.get_all("Sales Research Fact", filters={"parent": report, "parenttype": "Sales Research Report"},
                               parent_doctype="Sales Research Report",
                               fields=["statement", "evidence_url", "is_inference"], order_by="idx asc", limit=20)
        researched = frappe.db.get_value("Sales Research Report", report, "researched_at")
    return {"output": {"report": report}, "evidence": evidence_from_facts(facts, researched)}


def _run_generate_draft(inp: AgentExecutionInput) -> dict:
    from reckon_sales_agent.agents.content_agent import write_sequence

    campaign = _owned("Sales Campaign", inp.input_data["campaign"], inp.tenant_id)
    return {"output": {"steps_written": write_sequence(campaign, steps=int(inp.input_data.get("steps", 3)))}}


def _run_analyze_campaign(inp: AgentExecutionInput) -> dict:
    from reckon_sales_agent.agents.analytics_agent import dashboard

    campaign = inp.input_data.get("campaign")
    if campaign:
        _owned("Sales Campaign", campaign, inp.tenant_id)
    data = dashboard(inp.tenant_id, days=int(inp.input_data.get("days", 30)), campaign=campaign)
    return {"output": {"keys": sorted(data)[:30], "campaign": campaign}, "evidence": [
        {"summary": "Campaign analytics computed from Frappe records.", "verified": True,
         "retrieved_at": datetime.now(timezone.utc).isoformat()}]}


def _doer_runner(key: str):
    def run(inp: AgentExecutionInput) -> dict:
        from reckon_sales_agent.agents import orchestrator

        if key == "draft_campaign":  # the lead search must belong to this Company
            _owned("Sales Discovery Campaign", inp.input_data["discovery"], inp.tenant_id)
        step = orchestrator.Step("Governance", key, orchestrator.DO, key.replace("_", " "), ref=dict(inp.input_data))
        return {"output": {"result": trim(orchestrator.DOERS[key](inp.tenant_id, step))}}
    return run


def _run_launch_campaign(inp: AgentExecutionInput) -> dict:
    """Start the campaign the person approved. Same effect as ``api.approve_campaign``; the approver is the person who
    approved the step in the graph (their permission was checked when they decided and again by the worker)."""
    import frappe

    from reckon_sales_agent.agents.approvals import campaign_payload
    from reckon_sales_agent.agents.approvals import fingerprint as fp
    from reckon_sales_agent.campaigns.engine import build_members
    from reckon_sales_agent.contracts import ValidationFailed
    from reckon_sales_agent.usage import assert_entitled, log_activity

    approver = APPROVER.get()
    if not approver:
        raise PermissionDenied("A person must approve before a campaign starts.", detail="no approver in context")
    campaign = _owned("Sales Campaign", inp.input_data["campaign"], inp.tenant_id)
    if campaign.status == "Active":  # a resumed or repeated step: already launched under this approval
        return {"output": {"campaign": campaign.name, "launched": False, "note": "The campaign was already active."}}
    if campaign.status not in ("Draft", "Pending Approval", "Paused", "Approved"):
        raise ValidationFailed("This campaign cannot be started from its current state.", f"status {campaign.status}")
    if campaign.get("content_status") == "Needs review":
        raise ValidationFailed("The content check found issues. Review the campaign before it starts.",
                               "content needs review")
    assert_entitled(campaign.company)
    campaign.db_set({"status": "Active", "approved_by": approver, "approved_on": frappe.utils.now_datetime(),
                     "approval_fingerprint": fp(campaign_payload(campaign)), "approved_audience_size": 0})
    added = build_members(campaign)
    campaign.db_set("approved_audience_size", frappe.db.count("Sales Campaign Member", {"campaign": campaign.name}))
    log_activity(campaign.company, "campaign_approved", campaign, f"{added} members added", agent="Governance",
                 policy_outcome="approved by a person (agent run)")
    return {"output": {"campaign": campaign.name, "launched": True, "members_added": int(added or 0)}}


def _run_send_approved(inp: AgentExecutionInput) -> dict:
    """Send the approved messages of one campaign through ``engine.send_message``: that function re-checks the kill
    switch, suppression, consent and reachability, the WhatsApp 24-hour window, the campaign fingerprint, each
    message's own approval, sending hours, daily limits, pacing and entitlement, and sends nothing that fails one."""
    import frappe

    from reckon_sales_agent.campaigns.engine import send_message

    campaign = _owned("Sales Campaign", inp.input_data["campaign"], inp.tenant_id)
    names = frappe.get_all("Sales Outreach Message", filters={"company": inp.tenant_id, "campaign": campaign.name,
                                                              "status": "Approved"}, pluck="name",
                           order_by="creation asc", limit=int(inp.input_data.get("limit", 50)))
    sent = held = 0
    for name in names:
        if send_message(frappe.get_doc("Sales Outreach Message", name)):
            sent += 1
        else:
            held += 1
    return {"output": {"campaign": campaign.name, "sent": sent, "held_back": held, "checked": len(names)}}


DEFAULT_RUNNERS: dict[str, Callable[[AgentExecutionInput], dict]] = {
    "research_company": _run_research_company,
    "generate_draft": _run_generate_draft,
    "analyze_campaign": _run_analyze_campaign,
    "generate_media": run_generate_media,
    "generate_video": run_generate_video,
    "launch_campaign": _run_launch_campaign,
    "send_approved_message": _run_send_approved,
    **{action: _doer_runner(spec.doer) for action, spec in ACTIONS.items() if spec.doer},
}
