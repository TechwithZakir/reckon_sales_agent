"""Execution service: create/enqueue, worker revalidation, cancel, limits, recovery (RSA-208, RSA-209)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from runtime_fakes import Harness, WorkerKilled  # noqa: E402

from reckon_sales_agent.contracts import (  # noqa: E402
    BudgetExceeded,
    PermissionDenied,
    ProviderUnavailable,
    ValidationFailed,
)
from reckon_sales_agent.runtime import execution  # noqa: E402

TASKS = [{"action": "analyze_campaign"}, {"action": "generate_draft", "input_data": {"campaign": "C1"}}]


def ok(log, name):
    return lambda inp: log.append(name) or {"output": {"n": 1}}


def harness(**kw):
    log = []
    h = Harness(runners={"analyze_campaign": ok(log, "analyze"), "generate_draft": ok(log, "draft"),
                         "research_company": ok(log, "research")}, **kw)
    h.log = log
    return h


class CreateTests(unittest.TestCase):
    def test_creates_a_record_and_enqueues_by_id_only_without_committing(self):
        h = harness()
        out = h.create(TASKS)
        self.assertEqual(set(out), {"execution_id", "status", "estimated_cost", "approval_required", "trace_id"})
        rec = h.repo.get(out["execution_id"])
        self.assertEqual((rec["company"], rec["user"], rec["status"]), ("Acme", "ann@acme.test", "queued"))
        self.assertEqual(rec["thread_ref"], out["execution_id"])
        self.assertEqual(rec["trace_id"], out["trace_id"])
        self.assertEqual(h.queue, [(out["execution_id"], "run")])
        self.assertEqual(h.repo.commits, 0)  # the request's own transaction commits; enqueue_after_commit waits for it

    def test_validation_estimate_and_budget_come_before_anything_is_created(self):
        h = harness()
        for tasks, kw, error in (([], {}, ValidationFailed), ([{"action": "nope"}], {}, ValidationFailed),
                                 ([{"action": "generate_draft", "input_data": {"campaign": "C"}}],
                                  {"budget_limit": 0.001}, BudgetExceeded)):
            with self.assertRaises(error):
                h.create(tasks, **kw)
        with self.assertRaises(ValidationFailed):
            h.service.create("Acme", "u", "  ", TASKS)
        self.assertEqual((h.repo.rows, h.queue), ({}, []))

    def test_budget_exhausted_or_no_permission_blocks_creation(self):
        h = harness()
        h.checks.budget = False
        with self.assertRaises(BudgetExceeded):
            h.create(TASKS)
        h.checks.budget = True
        h.checks.denied.add("ann@acme.test")
        with self.assertRaises(PermissionDenied):
            h.create(TASKS)
        self.assertEqual(h.repo.rows, {})

    def test_the_same_idempotency_key_creates_and_enqueues_once(self):
        h = harness()
        first = h.create(TASKS, idempotency_key="k1")
        second = h.create(TASKS, idempotency_key="k1")
        self.assertEqual(first["execution_id"], second["execution_id"])
        self.assertEqual(len(h.queue), 1)
        other_company = h.create(TASKS, company="Other", user="x@other.test", idempotency_key="k1")
        self.assertNotEqual(other_company["execution_id"], first["execution_id"])

    def test_secrets_in_a_plan_are_refused(self):
        with self.assertRaises(ValidationFailed):
            harness().create([{"action": "analyze_campaign", "input_data": {"password": "x"}}])


class WorkerTests(unittest.TestCase):
    def test_runs_to_completion_with_heartbeat_and_cleans_up_its_checkpoint(self):
        h = harness()
        eid = h.create(TASKS)["execution_id"]
        self.assertEqual(h.service.execute(eid), "completed")
        rec = h.repo.get(eid)
        self.assertEqual((rec["status"], h.log), ("completed", ["analyze", "draft"]))
        self.assertTrue(rec["heartbeat"] and rec["started_epoch"] and rec["finished_epoch"])
        self.assertEqual(rec["iteration_count"], 2)
        self.assertNotIn(eid, h.store.rows)
        self.assertGreater(h.repo.commits, 0)

    def test_duplicate_jobs_are_idempotent(self):
        h = harness()
        eid = h.create(TASKS)["execution_id"]
        h.service.execute(eid)
        self.assertEqual(h.service.execute(eid), "skipped")
        self.assertEqual(h.log, ["analyze", "draft"])

    def test_a_second_worker_does_not_double_run_a_live_execution(self):
        h = harness()
        eid = h.create(TASKS)["execution_id"]
        h.repo.update(eid, status="running", heartbeat=h.clock())
        self.assertEqual(h.service.execute(eid), "skipped")
        self.assertEqual(h.log, [])

    def test_revalidation_failures_stop_the_run_before_any_agent_runs(self):
        cases = {
            "company inactive": lambda c: setattr(c, "active", False),
            "subscription lapsed": lambda c: setattr(c, "subscribed", False),
            "user lost permission": lambda c: c.denied.add("ann@acme.test"),
            "budget used up": lambda c: setattr(c, "budget", False),
        }
        for name, change in cases.items():
            h = harness()
            eid = h.create(TASKS)["execution_id"]
            change(h.checks)
            self.assertEqual(h.service.execute(eid), "stopped", name)
            rec = h.repo.get(eid)
            self.assertEqual(rec["status"], "failed", name)
            self.assertTrue(rec["error_summary"], name)
            self.assertEqual(h.log, [], name)

    def test_permission_lost_mid_run_stops_at_the_next_step(self):
        h = harness()
        h.runners["analyze_campaign"] = lambda inp: h.checks.denied.add("ann@acme.test") or {"output": {}}
        eid = h.create(TASKS)["execution_id"]
        h.service.execute(eid)
        self.assertEqual(h.repo.get(eid)["status"], "failed")
        self.assertEqual(h.log, [])  # the second step's guard refused

    def test_kill_switch_stops_only_customer_facing_work(self):
        h = harness()
        h.checks.kill = True
        eid = h.create(TASKS)["execution_id"]
        self.assertEqual(h.service.execute(eid), "completed")  # drafting and analysis are not outreach

    def test_cancel_while_queued_ends_it_and_the_job_does_nothing(self):
        h = harness()
        eid = h.create(TASKS)["execution_id"]
        self.assertEqual(h.service.cancel("Acme", "ann@acme.test", eid)["status"], "cancelled")
        self.assertEqual(h.service.execute(eid), "skipped")
        self.assertEqual(h.log, [])

    def test_cancel_while_running_stops_at_the_next_step(self):
        h = harness()
        eid = h.create(TASKS)["execution_id"]
        h.runners["analyze_campaign"] = lambda inp: h.service.cancel("Acme", "ann@acme.test", eid) and {"output": {}}
        h.service.execute(eid)
        self.assertEqual(h.repo.get(eid)["status"], "cancelled")
        self.assertEqual(h.log, [])

    def test_cancel_works_even_when_the_budget_is_gone(self):
        h = harness()
        eid = h.create(TASKS)["execution_id"]
        h.checks.budget = False
        h.checks.subscribed = False
        self.assertEqual(h.service.cancel("Acme", "ann@acme.test", eid)["status"], "cancelled")

    def test_timeout(self):
        h = harness(timeout=100)
        h.runners["analyze_campaign"] = lambda inp: setattr(h.clock, "t", h.clock.t + 500) or {"output": {}}
        eid = h.create(TASKS)["execution_id"]
        h.service.execute(eid)
        self.assertEqual(h.repo.get(eid)["status"], "timed_out")
        self.assertEqual(h.log, [])

    def test_iteration_limit(self):
        h = harness(max_iterations=1)
        eid = h.create(TASKS)["execution_id"]
        h.service.execute(eid)
        rec = h.repo.get(eid)
        self.assertEqual(rec["status"], "failed")
        self.assertIn("step limit", rec["error_summary"])
        self.assertEqual(h.log, ["analyze"])

    def test_retryable_errors_retry_and_then_succeed(self):
        h = harness()
        attempts = []

        def flaky(inp):
            attempts.append(1)
            if len(attempts) == 1:
                raise ProviderUnavailable("Busy.")
            return {"output": {}}
        h.runners["analyze_campaign"] = flaky
        eid = h.create(TASKS)["execution_id"]
        self.assertEqual(h.service.execute(eid), "completed")
        self.assertEqual((len(attempts), h.sleeps), (2, [0.5]))

    def test_an_unexpected_service_error_fails_the_run_and_is_logged_without_leaking(self):
        h = harness()
        eid = h.create(TASKS)["execution_id"]
        h.repo.update(eid, plan="not a list")  # corrupt record
        self.assertEqual(h.service.execute(eid), "failed")
        rec = h.repo.get(eid)
        self.assertEqual(rec["status"], "failed")
        self.assertEqual(h.repo.errors[0][1], eid)
        self.assertNotIn("not a list", rec["error_summary"])


class RecoveryTests(unittest.TestCase):
    def crash(self):
        h = harness()
        state = {"kill": True}

        def draft(inp):
            h.log.append("draft")
            if state["kill"]:
                raise WorkerKilled()
            return {"output": {}}
        h.runners["generate_draft"] = draft
        eid = h.create(TASKS)["execution_id"]
        with self.assertRaises(WorkerKilled):
            h.service.execute(eid)
        state["kill"] = False
        return h, eid

    def test_a_dead_worker_is_recovered_from_its_checkpoint(self):
        h, eid = self.crash()
        self.assertEqual(h.repo.get(eid)["status"], "running")
        self.assertEqual(h.service.recovery_sweep()["resumed"], 0)  # heartbeat still fresh
        h.clock.t += execution.HEARTBEAT_STALE_SECONDS + 1
        h.service = h.new_service()  # restarted worker process
        self.assertEqual(h.service.recovery_sweep()["resumed"], 1)
        self.assertEqual(h.repo.get(eid)["status"], "queued")
        self.assertEqual(h.queue[-1], (eid, "run"))
        self.assertEqual(h.service.execute(eid), "completed")
        self.assertEqual(h.log, ["analyze", "draft", "draft"])  # analysis was not repeated
        self.assertEqual(h.repo.get(eid)["run_count"], 1)

    def test_recovery_revalidates_so_a_lapsed_subscription_stops_it(self):
        h, eid = self.crash()
        h.clock.t += execution.HEARTBEAT_STALE_SECONDS + 1
        h.service.recovery_sweep()
        h.checks.subscribed = False
        self.assertEqual(h.service.execute(eid), "stopped")
        self.assertEqual(h.repo.get(eid)["status"], "failed")

    def test_recovery_is_bounded(self):
        h, eid = self.crash()
        h.repo.update(eid, run_count=execution.MAX_RECOVERIES)
        h.clock.t += execution.HEARTBEAT_STALE_SECONDS + 1
        self.assertEqual(h.service.recovery_sweep()["failed"], 1)
        self.assertEqual(h.repo.get(eid)["status"], "failed")

    def test_the_sweep_can_run_twice(self):
        h, eid = self.crash()
        h.clock.t += execution.HEARTBEAT_STALE_SECONDS + 1
        h.service.recovery_sweep()
        self.assertEqual(h.service.recovery_sweep()["resumed"], 0)  # now queued, not running


class CrossTenantTests(unittest.TestCase):
    def test_other_companies_get_the_same_answer_for_missing_and_foreign_runs(self):
        h = harness()
        eid = h.create(TASKS)["execution_id"]
        for call in (lambda: h.service.get("Other", "x@other.test", eid), lambda: h.service.get("Other", "x", "AEX-9999"),
                     lambda: h.service.cancel("Other", "x@other.test", eid),
                     lambda: h.service.resume("Other", "x@other.test", eid, approve=True, fingerprint="f")):
            with self.assertRaises(PermissionDenied):
                call()
        self.assertEqual(h.repo.get(eid)["status"], "queued")

    def test_get_returns_a_safe_view(self):
        h = harness()
        eid = h.create(TASKS)["execution_id"]
        view = h.service.get("Acme", "ann@acme.test", eid)
        self.assertEqual(view["company"], "Acme")
        for hidden in ("plan", "pending_decision", "idempotency_key", "thread_ref"):
            self.assertNotIn(hidden, view)

    def test_a_viewer_without_permission_is_refused(self):
        h = harness()
        eid = h.create(TASKS)["execution_id"]
        h.checks.denied.add("nobody@acme.test")
        with self.assertRaises(PermissionDenied):
            h.service.get("Acme", "nobody@acme.test", eid)


if __name__ == "__main__":
    unittest.main()
