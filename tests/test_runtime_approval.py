"""Human approval: pause, resume, reject, expire, wrong user, wrong Company (RSA-207)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from runtime_fakes import Harness  # noqa: E402

from reckon_sales_agent.contracts import PermissionDenied, ValidationFailed  # noqa: E402
from reckon_sales_agent.runtime.execution import APPROVAL_TTL_SECONDS  # noqa: E402

REVIEW = [{"action": "generate_draft", "input_data": {"campaign": "C1"}, "requires_review": True},
          {"action": "analyze_campaign"}]


def harness():
    calls = []
    h = Harness(runners={"generate_draft": lambda i: calls.append("draft") or {"output": {"steps_written": 3}},
                         "analyze_campaign": lambda i: calls.append("analyze") or {"output": {}}})
    h.calls = calls
    return h


def paused():
    h = harness()
    created = h.create(REVIEW)
    h.service.execute(created["execution_id"])
    return h, created["execution_id"]


class ApprovalTests(unittest.TestCase):
    def test_the_run_pauses_before_the_step_and_nothing_runs(self):
        h, eid = paused()
        rec = h.repo.get(eid)
        self.assertEqual(rec["status"], "waiting_approval")
        self.assertEqual(rec["approval_action"], "generate_draft")
        self.assertTrue(rec["approval_fingerprint"])
        self.assertEqual(h.calls, [])

    def test_a_paused_run_survives_a_worker_restart_and_resumes_after_approval(self):
        h, eid = paused()
        h.service = h.new_service()  # restart
        fp = h.repo.get(eid)["approval_fingerprint"]
        h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=fp)
        self.assertEqual(h.repo.get(eid)["status"], "queued")
        self.assertEqual(h.queue[-1], (eid, "resume"))
        h.service.execute(eid)
        self.assertEqual(h.repo.get(eid)["status"], "completed")
        self.assertEqual(h.calls, ["draft", "analyze"])
        self.assertEqual(h.repo.get(eid)["decided_by"], "boss@acme.test")

    def test_rejection_ends_the_run_and_nothing_customer_facing_runs(self):
        h, eid = paused()
        fp = h.repo.get(eid)["approval_fingerprint"]
        h.service.resume("Acme", "boss@acme.test", eid, approve=False, fingerprint=fp)
        h.service.execute(eid)
        self.assertEqual(h.repo.get(eid)["status"], "cancelled")
        self.assertEqual(h.calls, [])

    def test_an_expired_request_ends_the_run(self):
        h, eid = paused()
        fp = h.repo.get(eid)["approval_fingerprint"]
        h.clock.t += APPROVAL_TTL_SECONDS + 1
        with self.assertRaises(ValidationFailed):
            h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=fp)
        self.assertEqual(h.repo.get(eid)["status"], "timed_out")
        self.assertEqual(h.calls, [])

    def test_the_sweep_expires_old_requests(self):
        h, eid = paused()
        h.clock.t += APPROVAL_TTL_SECONDS + 1
        self.assertEqual(h.service.recovery_sweep()["expired"], 1)
        self.assertEqual(h.repo.get(eid)["status"], "timed_out")

    def test_a_user_without_permission_cannot_decide(self):
        h, eid = paused()
        fp = h.repo.get(eid)["approval_fingerprint"]
        h.checks.denied.add("intern@acme.test")
        with self.assertRaises(PermissionDenied):
            h.service.resume("Acme", "intern@acme.test", eid, approve=True, fingerprint=fp)
        self.assertEqual(h.repo.get(eid)["status"], "waiting_approval")

    def test_an_approver_who_loses_permission_before_the_worker_starts_stops_the_run(self):
        h, eid = paused()
        fp = h.repo.get(eid)["approval_fingerprint"]
        h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=fp)
        h.checks.denied.add("boss@acme.test")
        h.service.execute(eid)
        self.assertEqual(h.repo.get(eid)["status"], "failed")
        self.assertEqual(h.calls, [])

    def test_another_company_cannot_decide(self):
        h, eid = paused()
        fp = h.repo.get(eid)["approval_fingerprint"]
        with self.assertRaises(PermissionDenied):
            h.service.resume("Other", "boss@other.test", eid, approve=True, fingerprint=fp)
        self.assertEqual(h.repo.get(eid)["status"], "waiting_approval")

    def test_a_changed_fingerprint_voids_the_decision(self):
        h, eid = paused()
        with self.assertRaises(ValidationFailed):
            h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint="stale")
        self.assertEqual(h.calls, [])

    def test_a_run_that_is_not_waiting_cannot_be_resumed_and_a_decision_cannot_be_replayed(self):
        h, eid = paused()
        fp = h.repo.get(eid)["approval_fingerprint"]
        h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=fp)
        with self.assertRaises(ValidationFailed):  # second click: already queued
            h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=fp)

    def test_a_forged_decision_in_the_graph_cannot_approve_a_different_action(self):
        from langgraph.types import Command
        h, eid = paused()
        from reckon_sales_agent.runtime.checkpointer import PersistentSaver
        from reckon_sales_agent.runtime.graph import build_graph
        from reckon_sales_agent.runtime.nodes import Control
        graph = build_graph(Control("Acme", runners=h.runners), PersistentSaver("Acme", h.store))
        cfg = {"configurable": {"thread_id": eid}}
        list(graph.stream(Command(resume={"approved": True, "fingerprint": "not-the-one"}), cfg, stream_mode="updates"))
        self.assertEqual(graph.get_state(cfg).values["execution_status"], "cancelled")
        self.assertEqual(h.calls, [])


if __name__ == "__main__":
    unittest.main()
