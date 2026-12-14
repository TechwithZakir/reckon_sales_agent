"""Node adapters: contracts, policy first, retries, guard (RSA-204, RSA-205)."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402

from reckon_sales_agent.contracts import PermissionDenied, ProviderUnavailable, ValidationFailed  # noqa: E402
from reckon_sales_agent.runtime import nodes  # noqa: E402
from reckon_sales_agent.runtime.graph import build_graph  # noqa: E402
from reckon_sales_agent.runtime.state import initial_state  # noqa: E402

CFG = {"configurable": {"thread_id": "E1"}}


def go(plan, control):
    state = initial_state(tenant_id="Acme", user_id="u", execution_id="E1", objective="x", trace_id="t", plan=plan)
    graph = build_graph(control, InMemorySaver())
    list(graph.stream(state, CFG, stream_mode="updates"))
    return graph.get_state(CFG)


class NodeTests(unittest.TestCase):
    def test_each_node_returns_a_valid_agent_result(self):
        for action, data in (("research_company", {"prospect": "P"}), ("generate_draft", {"campaign": "C"}),
                             ("draft_replies", {}), ("analyze_campaign", {}), ("generate_media", {"brief": "A friendly product image"})):
            snap = go(nodes.validate_plan([{"action": action, "input_data": data}]),
                      nodes.Control("Acme", runners={action: lambda i: {"output": {"n": 1}}}))
            result = nodes.AgentExecutionResult(**snap.values["agent_results"][0])
            self.assertEqual(result.status, "completed", action)
            self.assertEqual(result.trace_id, "t")

    def test_the_input_contract_is_filled_from_state(self):
        seen = []
        go(nodes.validate_plan([{"action": "analyze_campaign", "input_data": {"days": 7}}]),
           nodes.Control("Acme", runners={"analyze_campaign": lambda i: seen.append(i) or {"output": {}}}))
        inp = seen[0]
        self.assertEqual((inp.tenant_id, inp.user_id, inp.execution_id, inp.trace_id), ("Acme", "u", "E1", "t"))
        self.assertEqual(inp.input_data, {"days": 7})

    def test_a_human_only_action_waits_and_its_agent_does_not_run(self):
        runner_calls = []
        spec = nodes.ActionSpec("Content", "launch_campaign", nodes.NoInput)  # policy matrix: human approval
        with patch.dict(nodes.ACTIONS, {"launch": spec}):
            snap = go(nodes.validate_plan([{"action": "launch"}]),
                      nodes.Control("Acme", runners={"launch": lambda i: runner_calls.append(i) or {"output": {}}}))
        self.assertEqual(runner_calls, [])
        self.assertEqual(snap.values["approval_status"], "pending")
        self.assertEqual(snap.values["agent_results"][0]["status"], "needs_approval")
        self.assertTrue(snap.next)

    def test_unknown_to_the_matrix_means_a_person_decides(self):
        spec = nodes.ActionSpec("Content", "something_new", nodes.NoInput)
        calls = []
        with patch.dict(nodes.ACTIONS, {"new": spec}):
            snap = go(nodes.validate_plan([{"action": "new"}]),
                      nodes.Control("Acme", runners={"new": lambda i: calls.append(1) or {"output": {}}}))
        self.assertEqual(calls, [])
        self.assertEqual(snap.values["approval_status"], "pending")

    def test_kill_switch_blocks_contact_actions_even_after_approval(self):
        calls = []
        spec = nodes.ActionSpec("Engagement", "send_approved_message", nodes.NoInput, customer_facing=True)
        with patch.dict(nodes.ACTIONS, {"send": spec}):
            plan = nodes.validate_plan([{"action": "send"}])
            control = nodes.Control("Acme", runners={"send": lambda i: calls.append(1) or {"output": {}}},
                                    kill_switch=lambda: True)
            snap = go(plan, control)
            self.assertEqual(snap.values["agent_results"][0]["status"], "blocked")
            self.assertEqual(snap.values["execution_status"], "failed")
        self.assertEqual(calls, [])

    def test_guard_failure_stops_the_step_before_the_agent_runs(self):
        calls = []

        def deny(state, spec):
            raise PermissionDenied("You no longer have permission to do this.")
        snap = go(nodes.validate_plan([{"action": "analyze_campaign"}]),
                  nodes.Control("Acme", guard=deny, runners={"analyze_campaign": lambda i: calls.append(1) or {}}))
        self.assertEqual(calls, [])
        self.assertEqual(snap.values["agent_results"][0]["status"], "blocked")
        self.assertEqual(snap.values["execution_status"], "failed")

    def test_retries_only_retryable_errors_with_backoff(self):
        attempts, sleeps = [], []

        def flaky(inp):
            attempts.append(1)
            if len(attempts) < 3:
                raise ProviderUnavailable("Busy.")
            return {"output": {"ok": True}}
        snap = go(nodes.validate_plan([{"action": "analyze_campaign"}]),
                  nodes.Control("Acme", sleep=sleeps.append, runners={"analyze_campaign": flaky}))
        self.assertEqual(snap.values["execution_status"], "completed")
        self.assertEqual((len(attempts), sleeps), (3, [0.5, 1.0]))

    def test_retries_are_bounded(self):
        attempts = []

        def down(inp):
            attempts.append(1)
            raise ProviderUnavailable("Busy.")
        snap = go(nodes.validate_plan([{"action": "analyze_campaign"}]),
                  nodes.Control("Acme", sleep=lambda s: None, runners={"analyze_campaign": down}))
        self.assertEqual(len(attempts), nodes.MAX_ATTEMPTS)
        self.assertEqual(snap.values["execution_status"], "failed")

    def test_non_retryable_errors_run_once(self):
        attempts = []

        def bad(inp):
            attempts.append(1)
            raise ValidationFailed("Nope.")
        snap = go(nodes.validate_plan([{"action": "analyze_campaign"}]),
                  nodes.Control("Acme", runners={"analyze_campaign": bad}))
        self.assertEqual(len(attempts), 1)
        self.assertEqual(snap.values["error"], "Nope.")

    def test_default_runners_check_company_ownership(self):
        import types
        frappe = types.ModuleType("frappe")
        frappe.db = types.SimpleNamespace(get_value=lambda dt, name, field: {"P1": "Other"}.get(name))
        with patch.dict(sys.modules, {"frappe": frappe}):
            with self.assertRaises(PermissionDenied):
                nodes._owned("Sales Prospect", "P1", "Acme")
            with self.assertRaises(PermissionDenied):  # missing looks the same as foreign
                nodes._owned("Sales Prospect", "P2", "Acme")

    def test_estimate_and_approval_preview(self):
        plan = nodes.validate_plan([{"action": "generate_draft", "input_data": {"campaign": "C"}},
                                    {"action": "analyze_campaign"}])
        self.assertEqual(nodes.estimate_plan(plan).amount, 0.05)
        self.assertFalse(nodes.plan_needs_approval(plan))
        plan[0]["requires_review"] = True
        self.assertTrue(nodes.plan_needs_approval(plan))


if __name__ == "__main__":
    unittest.main()


class EvidenceTests(unittest.TestCase):
    def test_facts_become_evidence_with_a_verified_flag_only_when_sourced(self):
        from reckon_sales_agent.runtime.evidence import evidence_from_facts

        items = evidence_from_facts([
            {"statement": "Sells rice", "evidence_url": "https://x.example/a", "is_inference": 0},
            {"statement": "Probably exports", "evidence_url": "https://x.example/a", "is_inference": 1},
            {"statement": "No source here", "evidence_url": "", "is_inference": 0}, {"statement": ""}])
        self.assertEqual([(i["summary"], i["verified"]) for i in items],
                         [("Sells rice", True), ("Probably exports", False), ("No source here", False)])
        nodes.AgentExecutionResult(task_id="t", status="completed", trace_id="t", evidence=items)  # valid contract
