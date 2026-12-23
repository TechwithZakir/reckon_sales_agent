"""Video Agent node: stops at storyboard review, never approves spend, ids only in state (no bench)."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from reckon_sales_agent.contracts import AgentExecutionInput, PermissionDenied, ProviderUnavailable  # noqa: E402
from reckon_sales_agent.contracts.video import VideoJobRef  # noqa: E402
from reckon_sales_agent.runtime import nodes, video_node  # noqa: E402
from reckon_sales_agent.runtime.graph import build_graph  # noqa: E402
from reckon_sales_agent.runtime.state import initial_state  # noqa: E402

CFG = {"configurable": {"thread_id": "E1"}}
BRIEF = {"brief": "A 15 second ad for cooking oil", "language": "Bangla", "aspect_ratio": "1:1", "target_seconds": 20}


class Service:
    def __init__(self, fail=None):
        self.requests, self.fail, self.forbidden_calls = [], fail, []

    def create_storyboard(self, company, user, request):
        self.requests.append((company, user, request))
        if self.fail:
            raise self.fail
        return VideoJobRef(job_id="VJ1", status="storyboard_review", estimated_cost=1.5, trace_id="t")

    def approve_storyboard(self, *a, **k):
        self.forbidden_calls.append("approve")

    def retry_scene(self, *a, **k):
        self.forbidden_calls.append("retry")


def registered():
    spec = nodes.ActionSpec("Media", "generate_draft", video_node.VideoInput, 0.5)
    return patch.dict(nodes.ACTIONS, {"generate_video": spec}), patch.dict(
        nodes.DEFAULT_RUNNERS, {"generate_video": video_node.run_generate_video})


def inp(data=None, **kw):
    return AgentExecutionInput(tenant_id="Acme", user_id="u", execution_id="E1", task_id="E1:0", trace_id="t",
                               objective="x", input_data=BRIEF if data is None else data, **kw)


def go(plan, control, tenant="Acme"):
    state = initial_state(tenant_id=tenant, user_id="u", execution_id="E1", objective="x", trace_id="t", plan=plan,
                          campaign_id="CAMP-1")
    graph = build_graph(control, InMemorySaver())
    list(graph.stream(state, CFG, stream_mode="updates"))
    return graph.get_state(CFG)


class RunnerTests(unittest.TestCase):
    def test_it_creates_a_storyboard_in_the_runs_own_company_and_user(self):
        svc = Service()
        out = video_node.run_generate_video(inp(campaign_id="CAMP-1", budget_limit=3.0), lambda: svc)
        company, user, request = svc.requests[0]
        self.assertEqual((company, user), ("Acme", "u"))
        self.assertEqual((request.campaign, request.language, request.aspect_ratio, request.target_seconds,
                          request.budget_limit), ("CAMP-1", "Bangla", "1:1", 20.0, 3.0))
        self.assertEqual(request.idempotency_key, "agent:E1:0")
        self.assertEqual(out["output"]["job_id"], "VJ1")

    def test_it_stops_at_review_and_never_approves_or_retries(self):
        svc = Service()
        out = video_node.run_generate_video(inp(), lambda: svc)
        self.assertEqual(out["output"]["review_status"], "needs_review")
        self.assertTrue(out["output"]["approval_required"])
        self.assertEqual(out["output"]["job_status"], "storyboard_review")
        self.assertEqual(svc.forbidden_calls, [])
        self.assertIn("approve", out["warnings"][0])

    def test_the_module_never_mentions_approving_a_storyboard(self):
        src = (Path(__file__).parents[1] / "reckon_sales_agent" / "runtime" / "video_node.py").read_text(encoding="utf-8")
        self.assertNotIn(".approve_storyboard", src)
        self.assertNotIn(".retry_scene", src)

    def test_the_output_holds_ids_and_numbers_only(self):
        blob = json.dumps(video_node.run_generate_video(inp(), lambda: Service())).lower()
        for word in ("http", "token", "drive_file_id", "base64", "bytes"):
            self.assertNotIn(word, blob)

    def test_bad_input_is_refused(self):
        for bad in ({}, {"brief": "hi"}, {"brief": "an ad", "company": "Other"}, {"brief": "an ad", "language": "x"},
                    {"brief": "an ad", "aspect_ratio": "1.91:1"}, {"brief": "an ad", "target_seconds": 90},
                    {"brief": "an ad", "target_seconds": 1}):
            with self.assertRaises(ValidationError):
                video_node.run_generate_video(inp(bad), lambda: Service())


class NodeTests(unittest.TestCase):
    def run_plan(self, svc, **control_kw):
        a, b = registered()
        with a, b:
            plan = nodes.validate_plan([{"action": "generate_video", "input_data": BRIEF}])
            control = nodes.Control("Acme", **control_kw)
            control.runners["generate_video"] = lambda i: video_node.run_generate_video(i, lambda: svc)
            return go(plan, control)

    def test_the_graph_runs_it_and_returns_a_valid_result(self):
        svc = Service()
        snap = self.run_plan(svc)
        result = nodes.AgentExecutionResult(**snap.values["agent_results"][0])
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.output["review_status"], "needs_review")
        self.assertEqual(len(svc.requests), 1)
        self.assertEqual(svc.forbidden_calls, [])

    def test_state_holds_only_ids_and_short_text(self):
        blob = json.dumps(self.run_plan(Service()).values, default=str).lower()
        for word in ("token", "drive_file_id", "base64", "http"):
            self.assertNotIn(word, blob)

    def test_a_guard_stops_it_before_the_service(self):
        svc = Service()

        def deny(state, spec):
            raise PermissionDenied("You cannot make videos.")

        snap = self.run_plan(svc, guard=deny)
        self.assertEqual(svc.requests, [])
        self.assertEqual(snap.values["agent_results"][0]["status"], "blocked")

    def test_a_retryable_error_is_retried_then_reported_in_plain_words(self):
        svc = Service(fail=ProviderUnavailable("The video service is busy.", detail="HTTP 503"))
        snap = self.run_plan(svc, sleep=lambda s: None)
        self.assertEqual(len(svc.requests), nodes.MAX_ATTEMPTS)
        result = snap.values["agent_results"][0]
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("503", json.dumps(result))

    def test_another_companys_run_is_stopped(self):
        a, b = registered()
        svc = Service()
        with a, b:
            plan = nodes.validate_plan([{"action": "generate_video", "input_data": BRIEF}])
            control = nodes.Control("Other", runners={"generate_video": lambda i: video_node.run_generate_video(i, lambda: svc)})
            go(plan, control, tenant="Acme")
        self.assertEqual(svc.requests, [])

    def test_build_video_node_is_the_shared_node_with_the_video_runner(self):
        svc = Service()
        node = video_node.build_video_node(nodes.Control("Acme"), lambda: svc)
        a, b = registered()
        with a, b:
            plan = nodes.validate_plan([{"action": "generate_video", "input_data": BRIEF}])
            state = initial_state(tenant_id="Acme", user_id="u", execution_id="E1", objective="x", trace_id="t", plan=plan)
            out = node(state)
        self.assertEqual(out["agent_results"][0]["output"]["job_id"], "VJ1")

    def test_it_imports_no_frappe_and_does_not_import_nodes_at_load_time(self):
        src = (Path(__file__).parents[1] / "reckon_sales_agent" / "runtime" / "video_node.py").read_text(encoding="utf-8")
        head = src.split("def build_video_node")[0]
        self.assertNotIn("import frappe", src)
        self.assertNotIn("runtime.nodes", head)


if __name__ == "__main__":
    unittest.main()
