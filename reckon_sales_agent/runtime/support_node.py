"""Support assistant node (action ``answer_support_question``): answers one customer message through the assistant job.

Same shape as ``media_node``: this module gives the shared agent node an input model and a runner. The runner never sends
anything itself: ``answer`` stores the Conv AI Answer and queues the reply through ``messages.queue_assistant_reply``,
which applies the send policy (auto only when the Company allowed it and every condition holds, otherwise a draft for
approval or a hand-over). The result carries ids and the decision only, never message text, tokens or addresses.

Registration in ``runtime.nodes.ACTIONS`` is a lead-owned change (see the CA4 notes). No Frappe import at module level.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from reckon_sales_agent.contracts import AgentExecutionInput

ACTION = "answer_support_question"
WAITING_NOTE = "The reply is waiting for a person to approve it before the customer sees it."


class SupportInput(BaseModel):
    """What a plan step may say: records only, never message text."""
    model_config = ConfigDict(extra="forbid")
    conversation: str = Field(min_length=1, max_length=140)
    message: str = Field(min_length=1, max_length=140)


def _default_answer(company: str, conversation: str, message: str, trace_id: str):
    from reckon_sales_agent.conversations.assistant import answer

    return answer.answer(company, conversation, message, trace_id)


def run_support_answer(inp: AgentExecutionInput, answer_fn: Callable[..., Any] | None = None) -> dict:
    data = SupportInput(**inp.input_data)
    result = (answer_fn or _default_answer)(inp.tenant_id, data.conversation, data.message, f"agent:{inp.task_id}"[:64])
    decision = str(getattr(getattr(result, "decision", None), "outcome", "handoff"))
    output: dict[str, Any] = {"answer_id": result.answer_id, "decision": decision, "language": result.language,
                              "citation_count": len(result.citations), "handoff_reason": result.handoff_reason,
                              "approval_required": decision != "auto"}
    return {"output": output, "warnings": [WAITING_NOTE] if decision == "draft" else []}


def build_support_node(control, answer_fn: Callable[..., Any] | None = None):
    from dataclasses import replace

    from reckon_sales_agent.runtime.nodes import make_agent_node

    runners = dict(control.runners)
    runners[ACTION] = lambda inp: run_support_answer(inp, answer_fn)
    return make_agent_node("Support", replace(control, runners=runners))
