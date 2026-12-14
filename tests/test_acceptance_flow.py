"""End-to-end acceptance for blueprint 17.5 steps 1 to 6 and 11 (agents, runtime and campaign flow), with fakes.

 1. the user creates a campaign objective (the Supervisor builds the plan)
 2. the Research Agent researches and returns evidence
 3. the user reviews the evidence (the run's steps and evidence are visible)
 4. the Content Agent prepares the campaign content
 5. the Media Agent starts a creative that stops at "needs review"
 6. generated output waits for a person: the launch and the send need approval and never run without it
 11. engagement and analytics records are available; usage and cost are recorded; a worker crash is recovered

Drive upload, Drive metadata, Canva and cleanup (steps 7 to 10, 12 to 14) belong to the media and storage streams.
No bench: every port is a fake (tests/runtime_fakes.py), the media service is a recording fake.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from runtime_fakes import Harness, WorkerKilled  # noqa: E402

from reckon_sales_agent.agents import analytics_media as am  # noqa: E402
from reckon_sales_agent.contracts import MediaJobRef, PermissionDenied, UsageRecord  # noqa: E402
from reckon_sales_agent.runtime import nodes  # noqa: E402
from reckon_sales_agent.runtime.checkpointer import PersistentSaver  # noqa: E402
from reckon_sales_agent.runtime.graph import build_graph  # noqa: E402
from reckon_sales_agent.runtime.guard import MemoryClaimStore  # noqa: E402
from reckon_sales_agent.runtime.media_node import run_generate_media  # noqa: E402
from reckon_sales_agent.runtime.observability import metrics_snapshot  # noqa: E402

OBJECTIVE = {"objective": "Win 5 new distributors in Chattogram", "campaign_id": "CAMP-1", "prospects": ["PROSPECT-1"], "research_market": True,
             "creatives": "image", "send": True}


def usage(cost, model="m", category="llm_in"):
    return UsageRecord(tenant_id="Acme", provider="fake", model=model, category=category, quantity=1000, unit="tokens",
                       cost=cost).model_dump(mode="json")


class FakeMediaService:
    def __init__(self):
        self.requests = []

    def create_generation(self, company, user, request):
        if request.idempotency_key not in {r.idempotency_key for r in self.requests}:
            self.requests.append(request)
        return MediaJobRef(job_id="JOB-1", status="needs_review", estimated_cost=0.04, approval_required=True,
                           trace_id="t")


class World:
    """The fake business: what each agent does, and what reaches customers."""

    def __init__(self):
        self.media = FakeMediaService()
        self.content = "v1"
        self.sent, self.launched, self.send_attempts, self.approvers = 0, 0, 0, []
        self.crash_on_first_send = True

    def runners(self):
        def research(inp):
            return {"output": {"report": "ok"}, "usage": [usage(0.01)],
                    "evidence": [{"source_url": "https://example.com/about", "summary": "Sells rice to 40 shops",
                                  "verified": True}]}

        def market(inp):
            return {"output": {"brief": "ready"}, "usage": [usage(0.02)],
                    "evidence": [{"summary": "Market size is a guess", "verified": False}]}

        def draft(inp):
            return {"output": {"steps_written": 3}, "usage": [usage(0.03, category="llm_out")]}

        def media(inp):
            out = run_generate_media(inp, lambda: self.media)
            out["usage"] = [usage(0.04, model="image-1", category="image")]
            return out

        def launch(inp):
            self.launched += 1
            self.approvers.append(nodes.APPROVER.get())
            return {"output": {"launched": True}}

        def send(inp):
            self.send_attempts += 1
            if self.crash_on_first_send:
                self.crash_on_first_send = False
                raise WorkerKilled()
            self.sent += 3
            return {"output": {"sent": 3}}

        def analyze(inp):
            return {"output": {"keys": ["kpis", "recommendations"]},
                    "evidence": [{"summary": "Computed from recorded events", "verified": True}]}
        return {"research_market": market, "research_company": research, "generate_draft": draft,
                "generate_media": media, "launch_campaign": launch, "send_approved_message": send,
                "analyze_campaign": analyze}

    def bind(self, task, tenant):
        return {"content": self.content} if task["action"] in ("launch_campaign", "send_approved_message") else {}


class AcceptanceTests(unittest.TestCase):
    def test_the_whole_flow(self):
        world = World()
        h = Harness(runners=world.runners(), bind=world.bind, claims=MemoryClaimStore())

        # 1. a plain objective becomes a plan and a queued run
        preview = h.service.preview("Acme", "ann@acme.test", OBJECTIVE)
        self.assertEqual(preview["stages"], ["research", "content", "media", "approval", "send", "analytics"])
        out = h.service.create_from_objective("Acme", "ann@acme.test", OBJECTIVE)
        eid = out["execution_id"]
        self.assertTrue(out["approval_required"])

        # 2-6. research, evidence, content, media (needs review), then the launch waits for a person
        self.assertEqual(h.service.execute(eid), "waiting_approval")
        view = h.service.get("Acme", "ann@acme.test", eid)
        by_action = {s["action"]: s["status"] for s in view["steps"]}
        self.assertEqual([by_action[a] for a in ("research_market", "research_company", "generate_draft",
                                                 "generate_media")], ["completed"] * 4)
        self.assertEqual(by_action["launch_campaign"], "needs_approval")
        self.assertEqual(world.launched, 0)  # nothing customer-facing ran
        self.assertEqual(world.sent, 0)

        # 3. the user can review the evidence the agents collected (verified and unverified are both kept)
        checkpoint = snapshot(h, eid)
        evidence = {e["summary"]: e["verified"] for e in checkpoint["evidence"]}
        self.assertTrue(evidence["Sells rice to 40 shops"])
        self.assertFalse(evidence["Market size is a guess"])
        self.assertEqual(checkpoint["evidence"][1]["source_url"], "https://example.com/about")

        # 5. the media step stopped at "needs review"; one job, keyed to the task, in this Company
        self.assertEqual(len(world.media.requests), 1)
        self.assertEqual(world.media.requests[0].idempotency_key, f"agent:{eid}:3")
        media_result = next(r for r in checkpoint["agent_results"] if r["task_id"] == f"{eid}:3")
        self.assertEqual(media_result["output"]["review_status"], "needs_review")

        # tenant isolation: another Company can neither see nor decide the run
        with self.assertRaises(PermissionDenied):
            h.service.get("Beta", "bo@beta.test", eid)
        with self.assertRaises(PermissionDenied):
            h.service.resume("Beta", "bo@beta.test", eid, approve=True, fingerprint=view["approval_fingerprint"])

        # 6. approval: the launch runs only after a matching approval, as the approver
        h.clock.t += 900
        h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=view["approval_fingerprint"])
        self.assertEqual(h.service.execute(eid), "waiting_approval")  # now the send waits, separately
        self.assertEqual((world.launched, world.approvers, world.send_attempts), (1, ["boss@acme.test"], 0))

        h.service = h.new_service()  # the worker restarts while the send waits
        view = h.service.get("Acme", "ann@acme.test", eid)
        h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=view["approval_fingerprint"])

        # 11. the worker dies while sending; the sweep recovers it from the checkpoint; nothing is repeated
        with self.assertRaises(WorkerKilled):
            h.service.execute(eid)
        h.clock.t += 600
        h.service = h.new_service()
        self.assertEqual(h.service.recovery_sweep()["resumed"], 1)
        self.assertEqual(h.service.execute(eid), "completed")
        self.assertEqual((world.launched, world.sent, len(world.media.requests)), (1, 3, 1))

        # 11. usage and cost are recorded; the run's facts are available to analytics and observability
        final = h.repo.get(eid)
        self.assertAlmostEqual(final["actual_cost"], 0.01 + 0.02 + 0.03 + 0.04, places=4)
        metrics = metrics_snapshot("Acme", 7, repo=h.repo, now=h.clock())
        self.assertEqual(metrics["by_status"]["completed"], 1)
        self.assertGreaterEqual(metrics["recovered_runs"], 1)
        self.assertGreaterEqual(metrics["approval_wait_seconds"]["max"], 900)
        self.assertAlmostEqual(metrics["cost"]["actual"], 0.1, places=4)
        done = h.service.get("Acme", "ann@acme.test", eid)
        self.assertTrue(all(s["status"] == "completed" for s in done["steps"]))
        tips = am.ai_recommendations(runs=metrics, media=self.media_view())
        self.assertTrue(tips)

    @staticmethod
    def media_view():
        usage_rows = [{"job": "JOB-1", "status": "Reconciled", "provider": "fake", "model": "image-1",
                       "estimated_cost": 0.04, "actual_cost": 0.04, "currency": "USD"}]
        return am.MediaAnalytics(days=30, usage=am.summarise_usage(usage_rows),
                                 waits=am.ApprovalWaits(1, 0.25, 0.25, 0, 0.0), jobs=am.JobOutcomes(1, 0, {"completed": 1}),
                                 approved_assets=1, monthly_limit=5.0)

    def test_editing_the_campaign_while_it_waits_stops_the_send(self):
        world = World()
        h = Harness(runners=world.runners(), bind=world.bind)
        eid = h.service.create_from_objective("Acme", "ann@acme.test", OBJECTIVE)["execution_id"]
        h.service.execute(eid)
        view = h.service.get("Acme", "ann@acme.test", eid)
        h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=view["approval_fingerprint"])
        world.content = "edited after approval"
        self.assertEqual(h.service.execute(eid), "failed")
        self.assertEqual((world.launched, world.sent), (0, 0))

    def test_a_rejected_launch_ends_the_run_with_nothing_sent(self):
        world = World()
        h = Harness(runners=world.runners(), bind=world.bind)
        eid = h.service.create_from_objective("Acme", "ann@acme.test", OBJECTIVE)["execution_id"]
        h.service.execute(eid)
        view = h.service.get("Acme", "ann@acme.test", eid)
        h.service.resume("Acme", "boss@acme.test", eid, approve=False, fingerprint=view["approval_fingerprint"])
        h.service.execute(eid)
        self.assertEqual(h.repo.get(eid)["status"], "cancelled")
        self.assertEqual((world.launched, world.sent), (0, 0))


def snapshot(h, eid):
    """The run's graph state at its checkpoint (what a person reviewing the run would be shown)."""
    rec = h.repo.get(eid)
    saver = PersistentSaver("Acme", h.store)
    saver.hydrate(rec["thread_ref"])
    graph = build_graph(h.service._control(rec, saver), saver)
    return graph.get_state({"configurable": {"thread_id": rec["thread_ref"]}}).values


if __name__ == "__main__":
    unittest.main()
