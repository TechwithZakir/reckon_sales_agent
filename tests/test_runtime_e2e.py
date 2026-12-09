"""Phase 1 gate: execute, pause, resume and recover with fakes, end to end through the service (RSA-210)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from runtime_fakes import Harness, WorkerKilled  # noqa: E402


class EndToEndTests(unittest.TestCase):
    def test_execute_pause_restart_resume_crash_recover_complete(self):
        log, state = [], {"kill": True}

        def draft(inp):
            log.append("draft")
            return {"output": {"steps_written": 3}}

        def analyze(inp):
            log.append("analyze")
            if state["kill"]:
                raise WorkerKilled()
            return {"output": {}}
        h = Harness(runners={"research_company": lambda i: log.append("research") or {"output": {}},
                             "generate_draft": draft, "analyze_campaign": analyze,
                             "generate_media": lambda i: log.append("media") or {"output": {}}})
        out = h.create([{"action": "research_company", "input_data": {"prospect": "P1"}},
                        {"action": "generate_draft", "input_data": {"campaign": "C1"}, "requires_review": True},
                        {"action": "analyze_campaign"}, {"action": "generate_media", "input_data": {"brief": "A friendly product image"}}])
        eid = out["execution_id"]
        self.assertTrue(out["approval_required"])

        self.assertEqual(h.service.execute(eid), "waiting_approval")  # 1. runs, then pauses before drafting
        self.assertEqual(log, ["research"])

        h.service = h.new_service()  # 2. worker restart while paused
        fp = h.service.get("Acme", "boss@acme.test", eid)["approval_fingerprint"]
        h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=fp)  # 3. a person approves

        with self.assertRaises(WorkerKilled):  # 4. the worker dies during analysis
            h.service.execute(eid)
        self.assertEqual(log, ["research", "draft", "analyze"])
        state["kill"] = False
        h.clock.t += 600
        h.service = h.new_service()
        self.assertEqual(h.service.recovery_sweep()["resumed"], 1)  # 5. the sweep re-queues it
        self.assertEqual(h.service.execute(eid), "completed")  # 6. it continues from the checkpoint
        self.assertEqual(log, ["research", "draft", "analyze", "analyze", "media"])  # approved draft was not repeated
        rec = h.repo.get(eid)
        self.assertEqual(rec["status"], "completed")
        self.assertEqual(rec["iteration_count"], 5)  # the approved step is dispatched twice: pause, then run
        self.assertEqual(rec["decided_by"], "boss@acme.test")


if __name__ == "__main__":
    unittest.main()
