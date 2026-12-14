"""The same step is never done twice by a graph run and the hourly autopilot (design 4.1: enforce limits)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from runtime_fakes import Harness  # noqa: E402

from reckon_sales_agent.runtime import guard  # noqa: E402


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


class GuardUnitTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.store = guard.MemoryClaimStore(self.clock)

    def test_second_caller_is_refused_while_the_first_holds_it(self):
        self.assertTrue(guard.claim_step("Acme", "research_market", None, "autopilot", self.store))
        self.assertFalse(guard.claim_step("Acme", "research_market", None, "E1:0", self.store))

    def test_the_same_owner_may_claim_again_after_a_crash(self):
        guard.claim_step("Acme", "research_market", None, "E1:0", self.store)
        self.assertTrue(guard.claim_step("Acme", "research_market", None, "E1:0", self.store))

    def test_another_company_is_independent(self):
        guard.claim_step("Acme", "research_market", None, "a", self.store)
        self.assertTrue(guard.claim_step("Beta", "research_market", None, "b", self.store))

    def test_a_finished_step_stays_claimed_for_its_window_then_frees(self):
        guard.claim_step("Acme", "research_market", None, "a", self.store)
        guard.complete_step("Acme", "research_market", None, "a", self.store)
        self.clock.t += 3600
        self.assertFalse(guard.claim_step("Acme", "research_market", None, "b", self.store))
        self.clock.t += 6 * 3600
        self.assertTrue(guard.claim_step("Acme", "research_market", None, "b", self.store))

    def test_a_failed_step_releases_the_claim(self):
        guard.claim_step("Acme", "draft_replies", None, "a", self.store)
        guard.release_step("Acme", "draft_replies", None, self.store)
        self.assertTrue(guard.claim_step("Acme", "draft_replies", None, "b", self.store))

    def test_a_dead_workers_claim_expires(self):
        guard.claim_step("Acme", "draft_replies", None, "a", self.store)
        self.clock.t += guard.IN_FLIGHT_SECONDS + 1
        self.assertTrue(guard.claim_step("Acme", "draft_replies", None, "b", self.store))

    def test_a_campaign_draft_is_identified_by_its_lead_search_not_by_counts(self):
        self.assertEqual(guard.step_key("Acme", "draft_campaign", {"discovery": "D1", "count": 9, "with_email": 3}),
                         guard.step_key("Acme", "draft_campaign", {"discovery": "D1"}))
        self.assertNotEqual(guard.step_key("Acme", "draft_campaign", {"discovery": "D1"}),
                            guard.step_key("Acme", "draft_campaign", {"discovery": "D2"}))

    def test_the_orchestrator_and_the_graph_share_one_guarded_set(self):
        from reckon_sales_agent.agents import orchestrator
        from reckon_sales_agent.runtime import nodes

        graph_side = {spec.doer for spec in nodes.ACTIONS.values() if spec.guarded}
        self.assertEqual(graph_side, set(orchestrator.GUARDED))


class GraphGuardTests(unittest.TestCase):
    def make(self, calls, fail=False):
        def run(inp):
            calls.append(inp.task_id)
            if fail:
                raise RuntimeError("boom")
            return {"output": {"ok": True}}
        self.store = guard.MemoryClaimStore()
        return Harness(runners={"research_market": run, "draft_replies": run}, claims=self.store)

    def test_the_graph_skips_a_step_the_autopilot_already_claimed(self):
        calls = []
        h = self.make(calls)
        guard.claim_step("Acme", "research_market", None, "autopilot", self.store)
        eid = h.create([{"action": "research_market"}])["execution_id"]
        self.assertEqual(h.service.execute(eid), "completed")
        self.assertEqual(calls, [])
        result = h.repo.get(eid)["summary"]
        self.assertIn("completed", result)

    def test_the_autopilot_skips_what_the_graph_just_did(self):
        calls = []
        h = self.make(calls)
        eid = h.create([{"action": "draft_replies"}])["execution_id"]
        h.service.execute(eid)
        self.assertEqual(len(calls), 1)
        self.assertFalse(guard.claim_step("Acme", "draft_replies", None, "autopilot", self.store))

    def test_a_failed_graph_step_frees_the_claim_for_a_retry(self):
        calls = []
        h = self.make(calls, fail=True)
        eid = h.create([{"action": "draft_replies"}])["execution_id"]
        self.assertEqual(h.service.execute(eid), "failed")
        self.assertTrue(guard.claim_step("Acme", "draft_replies", None, "autopilot", self.store))

    def test_a_recovered_run_continues_its_own_step(self):
        calls = []
        h = self.make(calls)
        eid = h.create([{"action": "research_market"}])["execution_id"]
        guard.claim_step("Acme", "research_market", None, f"{eid}:0", self.store)  # its first attempt died mid-step
        self.assertEqual(h.service.execute(eid), "completed")
        self.assertEqual(len(calls), 1)

    def test_a_step_held_by_another_owner_is_skipped_not_duplicated(self):
        calls = []
        h = self.make(calls)
        guard.claim_step("Acme", "research_market", None, "someone-else", self.store)
        eid = h.create([{"action": "research_market"}])["execution_id"]
        self.assertEqual(h.service.execute(eid), "completed")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
