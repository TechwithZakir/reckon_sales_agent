"""Supervisor graph: routing, limits, cancel, timeout, media stub, no cross-Company state (RSA-203, RSA-205)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402

from reckon_sales_agent.contracts import UsageRecord  # noqa: E402
from reckon_sales_agent.runtime.graph import build_graph, route  # noqa: E402
from reckon_sales_agent.runtime.nodes import Control, validate_plan  # noqa: E402
from reckon_sales_agent.runtime.state import initial_state  # noqa: E402

CFG = {"configurable": {"thread_id": "E1"}}
TASKS = [{"action": "research_company", "input_data": {"prospect": "P1"}},
         {"action": "generate_draft", "input_data": {"campaign": "C1"}},
         {"action": "draft_replies"}, {"action": "analyze_campaign"}, {"action": "generate_media", "input_data": {"brief": "A friendly product image"}}]


def start(tasks=TASKS, tenant="Acme", **kw):
    return initial_state(tenant_id=tenant, user_id="u", execution_id="E1", objective="x", trace_id="t",
                         plan=validate_plan(tasks), **kw)


def runners(log):
    def make(name):
        def run(inp):
            log.append((name, inp.tenant_id, inp.user_id, inp.trace_id))
            return {"output": {"ok": name}}
        return run
    return {a: make(a) for a in ("research_company", "generate_draft", "draft_replies", "analyze_campaign",
                                 "generate_media")}


def run(state, control):
    graph = build_graph(control, InMemorySaver())
    nodes = [next(iter(u)) for u in graph.stream(state, CFG, stream_mode="updates")]
    return graph.get_state(CFG).values, nodes


class GraphTests(unittest.TestCase):
    def test_runs_the_expected_node_sequence_with_company_user_and_trace_on_every_step(self):
        log = []
        values, nodes = run(start(), Control("Acme", runners=runners(log)))
        self.assertEqual([n for n in nodes if n != "supervisor"],
                         ["research", "content", "engagement", "analytics", "media"])
        self.assertEqual(values["execution_status"], "completed")
        self.assertEqual({(t, u, tr) for _, t, u, tr in log}, {("Acme", "u", "t")})
        self.assertEqual(len(values["agent_results"]), 5)

    def test_media_step_ends_needs_review_through_a_fake_service_and_never_publishes(self):
        from types import SimpleNamespace

        from reckon_sales_agent.runtime.media_node import run_generate_media

        class FakeMedia:
            def __init__(self):
                self.calls, self.publish_calls = [], []

            def create_generation(self, tenant_id, user_id, request):
                self.calls.append((tenant_id, user_id, request))
                return SimpleNamespace(job_id="J1", status="Queued", estimated_cost=0.04)

            def publish(self, *args, **kwargs):  # must never be reached
                self.publish_calls.append(args)
        service = FakeMedia()
        control = Control("Acme", runners={"generate_media": lambda inp: run_generate_media(inp, lambda: service)})
        values, _ = run(start([{"action": "generate_media", "input_data": {"brief": "A friendly product image"}}]),
                        control)
        result = values["agent_results"][0]
        self.assertEqual(values["execution_status"], "completed")
        self.assertEqual(result["output"]["review_status"], "needs_review")
        self.assertIs(result["output"]["approval_required"], True)
        self.assertEqual(result["output"]["job_id"], "J1")
        self.assertTrue(result["warnings"])
        self.assertEqual((len(service.calls), service.publish_calls), (1, []))
        self.assertEqual(service.calls[0][:2], ("Acme", "u"))
        self.assertEqual(service.calls[0][2].idempotency_key, "agent:E1:0")

    def test_iteration_limit_stops_the_run(self):
        values, nodes = run(start(max_iterations=2), Control("Acme", runners=runners([])))
        self.assertEqual(values["execution_status"], "failed")
        self.assertEqual(values["iteration_count"], 2)
        self.assertIn("step limit", values["error"])
        self.assertEqual(len([n for n in nodes if n != "supervisor"]), 2)

    def test_timeout_stops_the_run_before_the_next_step(self):
        now = {"t": 0.0}

        def slow(inp):
            now["t"] = 100.0
            return {"output": {}}
        control = Control("Acme", runners={"research_company": slow, "generate_draft": slow}, deadline=50.0,
                          now=lambda: now["t"])
        values, _ = run(start(TASKS[:2]), control)
        self.assertEqual(values["execution_status"], "timed_out")
        self.assertEqual(len(values["agent_results"]), 1)

    def test_cancel_between_nodes(self):
        flag = {"c": False}
        log = []

        def first(inp):
            flag["c"] = True
            return {"output": {}}
        control = Control("Acme", runners={**runners(log), "research_company": first}, cancelled=lambda: flag["c"])
        values, _ = run(start(), control)
        self.assertEqual(values["execution_status"], "cancelled")
        self.assertEqual(log, [])

    def test_a_step_that_fails_ends_the_run_and_later_steps_do_not_run(self):
        def boom(inp):
            raise RuntimeError("secret internal detail sk-abcdefghijklmnopqrstuvwxyz")
        log = []
        values, _ = run(start(TASKS[:2]), Control("Acme", runners={**runners(log), "research_company": boom}))
        self.assertEqual(values["execution_status"], "failed")
        self.assertNotIn("sk-", str(values))  # internals never reach state
        self.assertEqual(log, [])

    def test_spending_limit_stops_the_next_step(self):
        def costly(inp):
            usage = UsageRecord(tenant_id="Acme", execution_id="E1", job_id=None, provider="p", model="m",
                                category="llm_in", quantity=1, unit="call", cost=5.0, currency="USD",
                                at="2026-12-09T00:00:00Z")
            return {"output": {}, "usage": [usage.model_dump(mode="json")]}
        log = []
        values, _ = run(start(TASKS[:2], budget_limit=1.0), Control("Acme", runners={**runners(log),
                                                                                       "research_company": costly}))
        self.assertEqual(values["execution_status"], "failed")
        self.assertIn("spending limit", values["error"])
        self.assertEqual(values["actual_cost"], 5.0)
        self.assertEqual(log, [])

    def test_unknown_agent_in_state_fails_the_run(self):
        state = start()
        state["plan"][0]["agent"] = "Wizard"
        self.assertEqual(route(state, Control("Acme"))["execution_status"], "failed")

    def test_state_from_another_company_never_runs(self):
        log = []
        values, nodes = run(start(tenant="Other"), Control("Acme", runners=runners(log)))
        self.assertEqual(values["execution_status"], "failed")
        self.assertEqual(log, [])
        self.assertEqual(nodes, ["supervisor"])


if __name__ == "__main__":
    unittest.main()
