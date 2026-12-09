"""Media Agent node: policy first, AgentExecutionResult, no media or secrets in state, always needs review (no bench)."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from reckon_sales_agent.contracts import (  # noqa: E402
    AgentExecutionInput,
    MediaJobRef,
    PermissionDenied,
    ProviderUnavailable,
)
from reckon_sales_agent.runtime import media_node, nodes  # noqa: E402
from reckon_sales_agent.runtime.graph import build_graph  # noqa: E402
from reckon_sales_agent.runtime.state import initial_state  # noqa: E402

CFG = {"configurable": {"thread_id": "E1"}}
BRIEF = {"brief": "A bright banner for cooking oil", "language": "Bangla", "aspect_ratio": "4:5"}


class Service:
    def __init__(self, fail=None, approval_required=True):
        self.requests, self.fail, self.approval_required = [], fail, approval_required

    def create_generation(self, company, user, request):
        self.requests.append((company, user, request))
        if self.fail:
            raise self.fail
        return MediaJobRef(job_id="J1", status="queued", estimated_cost=0.04, approval_required=self.approval_required,
                           trace_id="t")


def registered():
    """The registration the lead adds to nodes.py (see the report): input model and runner."""
    spec = nodes.ActionSpec("Media", "generate_draft", media_node.MediaInput, 0.05)
    return patch.dict(nodes.ACTIONS, {"generate_media": spec}), patch.dict(
        nodes.DEFAULT_RUNNERS, {"generate_media": media_node.run_generate_media})


def go(plan, control, tenant="Acme"):
    state = initial_state(tenant_id=tenant, user_id="u", execution_id="E1", objective="x", trace_id="t", plan=plan,
                          campaign_id="CAMP-1")
    graph = build_graph(control, InMemorySaver())
    list(graph.stream(state, CFG, stream_mode="updates"))
    return graph.get_state(CFG)


def inp(data=None, **kw):
    return AgentExecutionInput(tenant_id="Acme", user_id="u", execution_id="E1", task_id="E1:0", trace_id="t",
                               objective="x", input_data=BRIEF if data is None else data, **kw)


class RunnerTests(unittest.TestCase):
    def test_it_starts_a_job_in_the_runs_own_company_and_user(self):
        svc = Service()
        out = media_node.run_generate_media(inp(campaign_id="CAMP-1", budget_limit=2.5), lambda: svc)
        company, user, request = svc.requests[0]
        self.assertEqual((company, user), ("Acme", "u"))
        self.assertEqual((request.campaign, request.language, request.aspect_ratio, request.budget_limit),
                         ("CAMP-1", "Bangla", "4:5", 2.5))
        self.assertEqual(request.idempotency_key, "agent:E1:0")  # a retry cannot make a second job
        self.assertEqual(out["output"]["job_id"], "J1")

    def test_generation_always_ends_in_needs_review_even_if_the_service_says_otherwise(self):
        out = media_node.run_generate_media(inp(), lambda: Service(approval_required=False))
        self.assertEqual(out["output"]["review_status"], "needs_review")
        self.assertTrue(out["output"]["approval_required"])
        self.assertIn("approve", out["warnings"][0])

    def test_the_output_holds_no_media_secrets_or_addresses(self):
        out = media_node.run_generate_media(inp(), lambda: Service())
        blob = json.dumps(out).lower()
        for word in ("http", "token", "drive_file_id", "base64", "bytes"):
            self.assertNotIn(word, blob)

    def test_bad_input_is_refused(self):
        for bad in ({}, {"brief": "hi"}, {"brief": "a banner", "company": "Other"}, {"brief": "a banner", "language": "x"}):
            with self.assertRaises(ValidationError):
                media_node.run_generate_media(inp(bad), lambda: Service())


class NodeTests(unittest.TestCase):
    def run_plan(self, svc, **control_kw):
        a, b = registered()
        with a, b:
            plan = nodes.validate_plan([{"action": "generate_media", "input_data": BRIEF}])
            control = nodes.Control("Acme", **control_kw)
            control.runners["generate_media"] = lambda i: media_node.run_generate_media(i, lambda: svc)
            return go(plan, control)

    def test_the_graph_runs_it_and_returns_a_valid_result(self):
        svc = Service()
        snap = self.run_plan(svc)
        result = nodes.AgentExecutionResult(**snap.values["agent_results"][0])
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.output["review_status"], "needs_review")
        self.assertEqual(result.trace_id, "t")
        self.assertEqual(len(svc.requests), 1)

    def test_state_holds_only_ids_and_short_text(self):
        snap = self.run_plan(Service())
        blob = json.dumps(snap.values, default=str).lower()
        for word in ("token", "drive_file_id", "base64", "http"):
            self.assertNotIn(word, blob)

    def test_policy_comes_first_a_kill_switch_or_guard_stops_it_before_the_service(self):
        svc = Service()

        def deny(state, spec):
            raise PermissionDenied("You cannot make media.")

        snap = self.run_plan(svc, guard=deny)
        self.assertEqual(svc.requests, [])
        self.assertEqual(snap.values["agent_results"][0]["status"], "blocked")

    def test_a_human_only_policy_pauses_before_the_service_is_called(self):
        svc = Service()
        spec = nodes.ActionSpec("Media", "launch_campaign", media_node.MediaInput)  # matrix: human approval
        with patch.dict(nodes.ACTIONS, {"generate_media": spec}):
            plan = nodes.validate_plan([{"action": "generate_media", "input_data": BRIEF}])
            control = nodes.Control("Acme", runners={"generate_media": lambda i: media_node.run_generate_media(i, lambda: svc)})
            snap = go(plan, control)
        self.assertEqual(svc.requests, [])
        self.assertEqual(snap.values["approval_status"], "pending")

    def test_a_retryable_error_is_retried_then_reported_in_plain_words(self):
        svc = Service(fail=ProviderUnavailable("The picture service is busy.", detail="HTTP 503"))
        snap = self.run_plan(svc, sleep=lambda s: None)
        self.assertEqual(len(svc.requests), nodes.MAX_ATTEMPTS)
        result = snap.values["agent_results"][0]
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("503", json.dumps(result))

    def test_another_companys_run_is_stopped(self):
        a, b = registered()
        with a, b:
            plan = nodes.validate_plan([{"action": "generate_media", "input_data": BRIEF}])
            svc = Service()
            control = nodes.Control("Other", runners={"generate_media": lambda i: media_node.run_generate_media(i, lambda: svc)})
            go(plan, control, tenant="Acme")
        self.assertEqual(svc.requests, [])

    def test_build_media_node_is_the_shared_node_with_the_media_runner(self):
        svc = Service()
        node = media_node.build_media_node(nodes.Control("Acme"), lambda: svc)
        a, b = registered()
        with a, b:
            plan = nodes.validate_plan([{"action": "generate_media", "input_data": BRIEF}])
            state = initial_state(tenant_id="Acme", user_id="u", execution_id="E1", objective="x", trace_id="t", plan=plan)
            out = node(state)
        self.assertEqual(out["agent_results"][0]["output"]["job_id"], "J1")
        self.assertEqual(out["cursor"], 1)

    def test_it_imports_no_frappe_and_does_not_import_nodes_at_load_time(self):
        src = (Path(__file__).parents[1] / "reckon_sales_agent" / "runtime" / "media_node.py").read_text(encoding="utf-8")
        head = src.split("def build_media_node")[0]
        self.assertNotIn("import frappe", src)
        self.assertNotIn("runtime.nodes", head)


if __name__ == "__main__":
    unittest.main()
