"""Every execution has a trace ID (design 16). Proof of how far it travels: API result -> stored run -> graph node input
-> node result -> structured log. The media job minted a NEW trace ID until contracts carried the runtime one (F-8);
that link is an expected failure so the gap stays visible and flips to a pass when fixed."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from media_world import World
from runtime_fakes import Harness

from reckon_sales_agent.contracts.agents import AgentExecutionInput
from reckon_sales_agent.runtime import observability as obs
from reckon_sales_agent.runtime.media_node import run_generate_media


class TraceFlowTests(unittest.TestCase):
    def test_the_trace_id_from_create_reaches_the_record_the_node_input_and_the_result(self):
        seen = []

        def runner(inp):
            seen.append(inp.trace_id)
            return {"output": {"ok": 1}}

        h = Harness(runners={"analyze_campaign": runner})
        out = h.create([{"action": "analyze_campaign"}])
        trace = out["trace_id"]
        self.assertRegex(trace, r"^[0-9a-f]{32}$")
        self.assertEqual(h.repo.get(out["execution_id"])["trace_id"], trace)
        self.assertEqual(h.service.execute(out["execution_id"]), "completed")
        self.assertEqual(seen, [trace])
        self.assertEqual(h.service.get("Acme", "ann@acme.test", out["execution_id"])["trace_id"], trace)

    def test_the_trace_id_survives_a_worker_restart_and_a_resume(self):
        seen = []
        h = Harness(runners={"analyze_campaign": lambda inp: seen.append(inp.trace_id) or {"output": {}},
                             "generate_draft": lambda inp: seen.append(inp.trace_id) or {"output": {}}})
        out = h.create([{"action": "analyze_campaign"}, {"action": "generate_draft", "input_data": {"campaign": "C1"}, "requires_review": True}])
        self.assertEqual(h.service.execute(out["execution_id"]), "waiting_approval")
        h.service = h.new_service()
        fp = h.service.get("Acme", "boss@acme.test", out["execution_id"])["approval_fingerprint"]
        resumed = h.service.resume("Acme", "boss@acme.test", out["execution_id"], approve=True, fingerprint=fp)
        self.assertEqual(resumed["trace_id"], out["trace_id"])
        h.service.execute(out["execution_id"])
        self.assertEqual(set(seen), {out["trace_id"]})

    def test_structured_log_lines_carry_the_trace_id_and_scrub_secrets(self):
        line = obs.log_event("approval_wait", trace_id="a" * 32, execution_id="E1", token="ya29.LEAK", note="ok")
        self.assertEqual(line["trace_id"], "a" * 32)
        self.assertNotIn("LEAK", str(line))

    @unittest.expectedFailure
    def test_the_media_job_started_by_a_graph_step_keeps_the_executions_trace_id(self):
        # Finding F-8: MediaStudioService.create_generation mints its own uuid, and MediaGenerationRequest has no
        # trace_id, so an execution's trace cannot be followed into the media job, its usage rows or its logs.
        w = World()
        self.addCleanup(w.cleanup)
        inp = AgentExecutionInput(tenant_id="acme", user_id="usr@acme", execution_id="E1", task_id="T1", objective="Promote",
                                  input_data={"brief": "A sunny shop front for our spring sale"}, trace_id="f" * 32)
        out = run_generate_media(inp, lambda: w.service)["output"]
        self.assertEqual(w.repo.jobs[out["job_id"]]["trace_id"], "f" * 32)


if __name__ == "__main__":
    unittest.main()
