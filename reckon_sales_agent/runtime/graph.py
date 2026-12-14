"""The supervisor graph (contracts.md section 3, ADR-002).

    START -> supervisor -> (research | content | engagement | analytics | media | approval_gate | END)
    every agent node and the approval gate return to the supervisor.

The supervisor is where limits live: cancellation flag, timeout, iteration limit and budget are checked before every
dispatch. ``route`` is a pure function, so the decisions are testable without LangGraph. The approval gate uses a
LangGraph interrupt; resume supplies the decision, and the gate re-derives everything it trusts from state.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from reckon_sales_agent.runtime.nodes import AGENT_NODES, Control, make_agent_node
from reckon_sales_agent.runtime.observability import log_event
from reckon_sales_agent.runtime.state import (
    CANCELLED,
    COMPLETED,
    FAILED,
    RUNNING,
    TIMED_OUT,
    SalesAgentState,
    trim,
    validate_state,
)

GATE = "approval_gate"


def route(state: dict, control: Control) -> dict:
    """Decide the next hop. Returns a state update whose ``active_agent`` names the node to run (None = finish)."""
    def finish(status: str, error: str | None = None) -> dict:
        return {"execution_status": status, "error": trim(error) if error else state.get("error"), "active_agent": None}

    if state.get("tenant_id") != control.tenant_id:
        return finish(FAILED, "This run's data belongs to another Company.")
    if state.get("execution_status") in (FAILED, CANCELLED, TIMED_OUT):  # a node already ended the run
        return finish(state["execution_status"])
    if control.cancelled():
        return finish(CANCELLED, "The run was cancelled.")
    if control.deadline is not None and control.now() >= control.deadline:
        return finish(TIMED_OUT, "The run took too long and was stopped.")
    limit = state.get("budget_limit")
    if limit is not None and state.get("actual_cost", 0) > limit:
        return finish(FAILED, "The run reached its spending limit and was stopped.")
    approval = state.get("approval_status")
    if approval == "pending":
        return {"active_agent": GATE, "execution_status": "waiting_approval"}
    if approval == "rejected":
        return finish(CANCELLED, "A person did not approve this step, so the run was stopped.")
    cursor = state.get("cursor", 0)
    if cursor >= len(state.get("plan", [])):
        return finish(COMPLETED)
    if state.get("iteration_count", 0) >= state.get("max_iterations", 12):
        log_event("max_iterations", trace_id=state.get("trace_id", ""), execution_id=state.get("execution_id"),
                  tenant_id=state.get("tenant_id"), iterations=state.get("iteration_count", 0))
        return finish(FAILED, "The run reached its step limit and was stopped.")
    agent = state["plan"][cursor]["agent"]
    if agent not in AGENT_NODES:
        return finish(FAILED, f"There is no agent called {agent}.")
    return {"active_agent": agent, "execution_status": RUNNING, "iteration_count": state.get("iteration_count", 0) + 1}


def make_gate(control: Control):
    def approval_gate(state: dict) -> dict:
        """Pause for a person. Nothing customer-facing has run for this step: the agent node stopped before acting."""
        task = state["plan"][state["cursor"]]
        decision: Any = interrupt({
            "execution_id": state["execution_id"], "tenant_id": state["tenant_id"], "action": task["action"],
            "fingerprint": state["approval_fingerprint"], "trace_id": state["trace_id"],
        })
        decision = decision if isinstance(decision, dict) else {}
        if decision.get("approved") is True and decision.get("fingerprint") == state["approval_fingerprint"]:
            return {"approval_status": "approved", "execution_status": RUNNING,
                    "approved_by": trim(decision.get("decided_by"), 140) or None}
        return {"approval_status": "rejected", "execution_status": RUNNING}
    return approval_gate


def build_graph(control: Control, checkpointer):
    """Compile the supervisor graph for one execution. ``control`` carries the tenant and the limits."""
    graph = StateGraph(SalesAgentState)
    graph.add_node("supervisor", lambda state: route(state, control))
    for agent, node_name in AGENT_NODES.items():
        graph.add_node(node_name, make_agent_node(agent, control))
    graph.add_node(GATE, make_gate(control))
    graph.add_edge(START, "supervisor")

    def choose(state: dict) -> str:
        active = state.get("active_agent")
        if active is None:
            return END
        return GATE if active == GATE else AGENT_NODES[active]

    targets = {name: name for name in (*AGENT_NODES.values(), GATE)} | {END: END}
    graph.add_conditional_edges("supervisor", choose, targets)
    for node_name in (*AGENT_NODES.values(), GATE):
        graph.add_edge(node_name, "supervisor")
    return graph.compile(checkpointer=checkpointer)


def check_state(state: dict) -> dict:
    return validate_state(state)
