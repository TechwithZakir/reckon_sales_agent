"""Structured secret-free events and metrics_snapshot (design 5.1 trace identifiers, 16 observability)."""
import json
import logging
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from runtime_fakes import Harness  # noqa: E402

from reckon_sales_agent.runtime import observability as obs  # noqa: E402


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(json.loads(record.getMessage()))


class EventTests(unittest.TestCase):
    def setUp(self):
        self.cap = Capture()
        obs.logger.addHandler(self.cap)
        obs.logger.setLevel(logging.INFO)

    def tearDown(self):
        obs.logger.removeHandler(self.cap)

    def events(self):
        return [r["event"] for r in self.cap.records]

    def test_a_clean_run_logs_start_and_finish_with_the_trace_id(self):
        h = Harness(runners={"analyze_campaign": lambda i: {"output": {}}})
        out = h.create([{"action": "analyze_campaign"}])
        h.service.execute(out["execution_id"])
        self.assertEqual(self.events(), ["graph_started", "graph_finished"])
        self.assertTrue(all(r["trace_id"] == out["trace_id"] for r in self.cap.records))
        self.assertEqual(self.cap.records[-1]["status"], "completed")

    def test_failure_is_logged_as_graph_failed(self):
        def boom(inp):
            raise RuntimeError("secret detail")
        h = Harness(runners={"analyze_campaign": boom})
        h.service.execute(h.create([{"action": "analyze_campaign"}])["execution_id"])
        self.assertIn("graph_failed", self.events())

    def test_approval_wait_is_logged_when_it_starts_and_when_it_is_decided(self):
        h = Harness(runners={"launch_campaign": lambda i: {"output": {}}})
        eid = h.create([{"action": "launch_campaign", "input_data": {"campaign": "C"}}])["execution_id"]
        h.service.execute(eid)
        h.clock.t += 600
        fp = h.service.get("Acme", "boss@acme.test", eid)["approval_fingerprint"]
        h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=fp)
        waits = [r for r in self.cap.records if r["event"] == "approval_wait"]
        self.assertEqual([w["phase"] for w in waits], ["started", "decided"])
        self.assertAlmostEqual(waits[1]["waited_seconds"], 600, delta=1)

    def test_a_restart_is_logged_as_checkpoint_recovered(self):
        h = Harness(runners={"launch_campaign": lambda i: {"output": {}}})
        eid = h.create([{"action": "launch_campaign", "input_data": {"campaign": "C"}}])["execution_id"]
        h.service.execute(eid)
        fp = h.service.get("Acme", "boss@acme.test", eid)["approval_fingerprint"]
        h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=fp)
        h.service = h.new_service()
        h.service.execute(eid)
        self.assertIn("checkpoint_recovered", self.events())

    def test_the_iteration_limit_is_logged(self):
        h = Harness(runners={"analyze_campaign": lambda i: {"output": {}}}, max_iterations=2)
        h.service.execute(h.create([{"action": "analyze_campaign"}] * 4)["execution_id"])
        self.assertIn("max_iterations", self.events())

    def test_events_never_carry_secrets(self):
        record = obs.log_event("graph_failed", trace_id="t", api_key="sk-abcdefghijklmnopqrstuvwxyz", token="x",
                               error="Bearer abcdefghijklmnopqrstuvwxyz0123", note="fine", nested={"a": 1})
        self.assertNotIn("api_key", record)
        self.assertNotIn("token", record)
        self.assertEqual(record["error"], "[removed]")
        self.assertEqual(record["note"], "fine")
        self.assertNotIn("nested", record)
        self.assertNotIn("sk-", json.dumps(self.cap.records))

    def test_text_is_cut_short(self):
        self.assertEqual(len(obs.log_event("graph_failed", trace_id="t", error="x" * 5000)["error"]), obs.MAX_VALUE)


class MetricsTests(unittest.TestCase):
    NOW = 2_000_000.0

    def rows(self):
        return [
            {"status": "completed", "started_epoch": 100, "finished_epoch": 160, "estimated_cost": 0.1, "actual_cost": 0.08,
             "run_count": 0, "summary": json.dumps({"tasks": [], "approval_wait_seconds": 3600})},
            {"status": "completed", "started_epoch": 100, "finished_epoch": 400, "estimated_cost": 0.2, "actual_cost": 0.2,
             "run_count": 2, "summary": json.dumps([])},
            {"status": "failed", "started_epoch": 100, "finished_epoch": 130, "run_count": 1},
            {"status": "waiting_approval", "approval_expires": self.NOW + 72 * 3600 - 7200},
            {"status": "running", "heartbeat": self.NOW - 900},
            {"status": "queued"},
        ]

    def test_shape_and_counts(self):
        m = obs.summarise(self.rows(), self.NOW, 7)
        self.assertEqual(m["total"], 6)
        self.assertEqual(m["by_status"]["completed"], 2)
        self.assertEqual(m["by_status"]["failed"], 1)
        self.assertEqual(m["active"], {"queued": 1, "running": 1, "waiting_approval": 1})
        self.assertEqual(m["stale_running"], 1)
        self.assertEqual(m["recovered_runs"], 1)  # run_count 2 -> one recovery
        self.assertAlmostEqual(m["failure_rate"], 1 / 3, places=3)
        self.assertEqual(set(m["duration_seconds"]), {"count", "avg", "p50", "p95", "max"})
        self.assertEqual(m["duration_seconds"]["count"], 3)
        self.assertEqual(m["duration_seconds"]["max"], 300.0)
        self.assertEqual(m["approval_wait_seconds"]["count"], 1)
        self.assertEqual(m["approval_wait_seconds"]["max"], 3600.0)
        self.assertEqual(m["approval_wait_seconds"]["waiting_now"], 1)
        self.assertEqual(m["approval_wait_seconds"]["oldest_waiting"], 7200.0)
        self.assertAlmostEqual(m["cost"]["actual"], 0.28)

    def test_empty_window_is_all_zeros_not_missing(self):
        m = obs.summarise([], self.NOW)
        self.assertEqual(m["total"], 0)
        self.assertEqual(m["failure_rate"], 0.0)
        self.assertEqual(m["duration_seconds"]["avg"], 0.0)

    def test_it_reads_through_the_repo_and_one_company(self):
        h = Harness(runners={"analyze_campaign": lambda i: {"output": {}}})
        mine = h.create([{"action": "analyze_campaign"}])["execution_id"]
        h.create([{"action": "analyze_campaign"}], company="Beta", user="bo@beta.test")
        h.service.execute(mine)
        m = obs.metrics_snapshot("Acme", 7, repo=h.repo, now=h.clock())
        self.assertEqual(m["total"], 1)
        self.assertEqual(m["by_status"]["completed"], 1)
        self.assertEqual(obs.metrics_snapshot(None, 7, repo=h.repo, now=h.clock())["total"], 2)

    def test_the_wait_recorded_at_decision_time_reaches_the_metrics(self):
        h = Harness(runners={"launch_campaign": lambda i: {"output": {}}})
        eid = h.create([{"action": "launch_campaign", "input_data": {"campaign": "C"}}])["execution_id"]
        h.service.execute(eid)
        h.clock.t += 1800
        fp = h.service.get("Acme", "boss@acme.test", eid)["approval_fingerprint"]
        h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=fp)
        h.service.execute(eid)
        m = obs.metrics_snapshot("Acme", 7, repo=h.repo, now=h.clock())
        self.assertAlmostEqual(m["approval_wait_seconds"]["max"], 1800, delta=1)


if __name__ == "__main__":
    unittest.main()
