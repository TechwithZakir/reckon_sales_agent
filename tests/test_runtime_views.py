"""Run visibility: list, get with steps, cancel, resume, retry, preview and the media budget check (design 4.1, 15.2)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from runtime_fakes import Harness  # noqa: E402

from reckon_sales_agent.contracts import BudgetExceeded, PermissionDenied, ValidationFailed  # noqa: E402
from reckon_sales_agent.runtime import views  # noqa: E402

TASKS = [{"action": "research_company", "input_data": {"prospect": "P1"}},
         {"action": "generate_draft", "input_data": {"campaign": "C1"}},
         {"action": "analyze_campaign"}]


def ok(inp):
    return {"output": {"n": 1}}


class StepViewTests(unittest.TestCase):
    def test_build_steps_marks_each_task(self):
        plan = [{"agent": "Research", "action": "research_market"}, {"agent": "Content", "action": "generate_draft"},
                {"agent": "Analytics", "action": "analyze_campaign"}]
        summary = {"tasks": [{"task": "E:0", "status": "completed"}, {"task": "E:1", "status": "needs_approval"}]}
        steps = views.build_steps(plan, summary, "waiting_approval")
        self.assertEqual([s["status"] for s in steps], ["completed", "needs_approval", "pending"])

    def test_the_last_result_of_a_step_wins(self):
        plan = [{"agent": "Content", "action": "generate_draft"}]
        summary = [{"task": "E:0", "status": "needs_approval"}, {"task": "E:0", "status": "completed"}]
        self.assertEqual(views.build_steps(plan, summary, "completed")[0]["status"], "completed")

    def test_first_incomplete(self):
        plan = [{"agent": "a", "action": "x"}] * 3
        summary = {"tasks": [{"task": "E:0", "status": "completed"}, {"task": "E:1", "status": "failed"}]}
        self.assertEqual(views.first_incomplete(plan, summary), 1)

    def test_old_list_shaped_summaries_still_read(self):
        self.assertEqual(views.parse_summary('[{"task": "E:0", "status": "completed"}]')["tasks"][0]["status"], "completed")


class ServiceViewTests(unittest.TestCase):
    def test_get_shows_steps_and_no_inputs(self):
        h = Harness(runners={k: ok for k in ("research_company", "generate_draft", "analyze_campaign")})
        eid = h.create(TASKS)["execution_id"]
        h.service.execute(eid)
        view = h.service.get("Acme", "ann@acme.test", eid)
        self.assertEqual([s["status"] for s in view["steps"]], ["completed"] * 3)
        self.assertEqual(view["steps"][0]["label"], "Research a company")
        self.assertNotIn("plan", view)
        self.assertNotIn("P1", str(view))

    def test_list_is_per_company_and_filterable(self):
        h = Harness(runners={k: ok for k in ("research_company", "generate_draft", "analyze_campaign")})
        mine = h.create(TASKS)["execution_id"]
        h.create(TASKS, company="Beta", user="bo@beta.test")
        h.service.execute(mine)
        out = h.service.list("Acme", "ann@acme.test")
        self.assertEqual([r["name"] for r in out["items"]], [mine])
        self.assertEqual(h.service.list("Acme", "ann@acme.test", status="Completed")["count"], 1)
        self.assertEqual(h.service.list("Acme", "ann@acme.test", status="failed")["count"], 0)
        with self.assertRaises(ValidationFailed):
            h.service.list("Acme", "ann@acme.test", status="bogus")

    def test_list_needs_permission(self):
        h = Harness()
        h.checks.denied.add("eve@acme.test")
        with self.assertRaises(PermissionDenied):
            h.service.list("Acme", "eve@acme.test")

    def test_get_of_another_companys_run_is_denied(self):
        h = Harness()
        other = h.create(TASKS, company="Beta", user="bo@beta.test")["execution_id"]
        with self.assertRaises(PermissionDenied):
            h.service.get("Acme", "ann@acme.test", other)

    def test_cancel_a_waiting_run(self):
        h = Harness(runners={"generate_draft": ok})
        eid = h.create([{"action": "generate_draft", "input_data": {"campaign": "C"}, "requires_review": True}])["execution_id"]
        h.service.execute(eid)
        self.assertEqual(h.service.cancel("Acme", "ann@acme.test", eid)["status"], "cancelled")


class RetryTests(unittest.TestCase):
    def failing(self):
        state = {"fail": True}

        def draft(inp):
            if state["fail"]:
                raise RuntimeError("provider exploded")
            return {"output": {}}
        return state, Harness(runners={"research_company": ok, "generate_draft": draft, "analyze_campaign": ok})

    def test_retry_starts_at_the_first_unfinished_step(self):
        state, h = self.failing()
        eid = h.create(TASKS)["execution_id"]
        self.assertEqual(h.service.execute(eid), "failed")
        state["fail"] = False
        out = h.service.retry("Acme", "ann@acme.test", eid)
        new = h.repo.get(out["execution_id"])
        self.assertEqual([t["action"] for t in new["plan"]], ["generate_draft", "analyze_campaign"])
        self.assertEqual(out["retried_from"], eid)
        self.assertEqual(h.service.execute(out["execution_id"]), "completed")

    def test_repeating_the_click_returns_the_same_new_run(self):
        state, h = self.failing()
        eid = h.create(TASKS)["execution_id"]
        h.service.execute(eid)
        first = h.service.retry("Acme", "ann@acme.test", eid)["execution_id"]
        self.assertEqual(h.service.retry("Acme", "ann@acme.test", eid)["execution_id"], first)

    def test_only_failed_runs_can_be_retried(self):
        h = Harness(runners={"research_company": ok})
        eid = h.create([TASKS[0]])["execution_id"]
        with self.assertRaises(ValidationFailed):
            h.service.retry("Acme", "ann@acme.test", eid)

    def test_retry_of_another_companys_run_is_denied(self):
        state, h = self.failing()
        eid = h.create(TASKS, company="Beta", user="bo@beta.test")["execution_id"]
        with self.assertRaises(PermissionDenied):
            h.service.retry("Acme", "ann@acme.test", eid)

    def test_retry_keeps_customer_facing_steps_gated(self):
        h = Harness(runners={})
        eid = h.create([{"action": "launch_campaign", "input_data": {"campaign": "C"}}])["execution_id"]
        h.repo.rows[eid]["status"] = "failed"
        out = h.service.retry("Acme", "ann@acme.test", eid)
        self.assertTrue(out["approval_required"])


class MediaBudgetTests(unittest.TestCase):
    MEDIA = [{"action": "generate_media", "input_data": {"brief": "A bright poster for rice"}}]

    def test_creating_a_media_plan_needs_media_budget(self):
        h = Harness()
        h.checks.media_budget = False
        with self.assertRaisesRegex(BudgetExceeded, "picture and video"):
            h.create(self.MEDIA)

    def test_a_plan_without_media_ignores_the_media_budget(self):
        h = Harness()
        h.checks.media_budget = False
        h.create([TASKS[0]])

    def test_the_worker_rechecks_before_a_media_step(self):
        calls = []
        h = Harness(runners={"generate_media": lambda i: calls.append(1) or {"output": {}}})
        eid = h.create(self.MEDIA)["execution_id"]
        h.checks.media_budget = False  # the month's money ran out while the run waited in the queue
        self.assertEqual(h.service.execute(eid), "failed")
        self.assertEqual(calls, [])

    def test_the_ai_quota_is_still_checked(self):
        h = Harness()
        h.checks.budget = False
        with self.assertRaises(BudgetExceeded):
            h.create(self.MEDIA)


class PreviewTests(unittest.TestCase):
    SPEC = {"objective": "Win distributors in Khulna", "campaign_id": "C1", "creatives": "image", "send": True}

    def test_preview_lists_steps_and_what_waits_for_a_person(self):
        h = Harness()
        out = h.service.preview("Acme", "ann@acme.test", self.SPEC)
        self.assertEqual(out["stages"], ["research", "content", "media", "approval", "send", "analytics"])
        self.assertTrue(out["approval_required"])
        self.assertTrue([s for s in out["plan"] if s["needs_approval"]])

    def test_a_bad_objective_gets_a_plain_message(self):
        h = Harness()
        with self.assertRaises(ValidationFailed):
            h.service.preview("Acme", "ann@acme.test", {"objective": "ok objective", "launch": True})

    def test_create_from_objective_queues_a_run_that_waits_before_customers(self):
        calls = []
        h = Harness(runners={a: (lambda i: calls.append(i.task_id) or {"output": {}})
                             for a in ("research_market", "generate_draft", "generate_media", "analyze_campaign",
                                       "launch_campaign", "send_approved_message")})
        out = h.service.create_from_objective("Acme", "ann@acme.test", self.SPEC)
        self.assertEqual(h.service.execute(out["execution_id"]), "waiting_approval")
        self.assertEqual(len(calls), 3)  # research, draft, media; launch and send have not run


if __name__ == "__main__":
    unittest.main()
