"""Lead source analytics (LA3): rates, cost, yield-drop, circuit breaker and grouping. No Frappe, no bench."""
import unittest

from reckon_sales_agent.leadstats import aggregate, breaker
from reckon_sales_agent.leadstats.metrics import (
    JobYield,
    estimated_cost,
    estimated_requests,
    parse_unit_costs,
    rate,
    unit_cost,
    yield_dropped,
    zero_yield_queries,
)


class MetricsTests(unittest.TestCase):
    def test_rate_and_unit_cost_never_divide_by_zero(self):
        self.assertIsNone(rate(3, 0))
        self.assertEqual(rate(1, 3), 33.3)
        self.assertIsNone(unit_cost(5.0, 0))
        self.assertIsNone(unit_cost(None, 4))
        self.assertEqual(unit_cost(1.0, 4), 0.25)
        self.assertEqual(unit_cost(0.0, 4), 0.0)  # a known zero cost is a real zero

    def test_unit_costs_ignore_junk(self):
        self.assertEqual(parse_unit_costs({"brave": 0.005, "x": "9", "y": -1, "z": True, "w": 2}),
                         {"brave": 0.005, "w": 2.0})
        self.assertEqual(parse_unit_costs(None), {})

    def test_requests_count_retries(self):
        self.assertEqual(estimated_requests(4, 2), 6)
        self.assertEqual(estimated_requests(None, None), 0)
        self.assertEqual(estimated_cost(6, 0.01), 0.06)
        self.assertIsNone(estimated_cost(6, None))

    def test_zero_yield_queries(self):
        rows = [{"status": "Done", "results": 0}, {"status": "Done", "results": 4},
                {"status": "Failed", "results": 0}, {"status": "Planned"}]
        self.assertEqual(len(zero_yield_queries(rows)), 1)


class YieldDropTests(unittest.TestCase):
    def history(self, *results):
        return [JobYield(5, r) for r in results]

    def test_a_productive_source_returning_nothing_is_flagged(self):
        flag, baseline = yield_dropped(self.history(20, 18, 25, 22, 0))
        self.assertTrue(flag)
        self.assertEqual(baseline, 21.2)

    def test_still_productive_is_quiet(self):
        self.assertFalse(yield_dropped(self.history(20, 18, 25, 22, 3))[0])

    def test_new_source_with_little_history_is_quiet(self):
        self.assertFalse(yield_dropped(self.history(20, 18, 0))[0])

    def test_a_source_that_never_found_much_is_quiet(self):
        self.assertFalse(yield_dropped(self.history(1, 0, 2, 1, 0))[0])

    def test_runs_that_made_no_searches_do_not_count(self):
        hist = self.history(20, 18, 25, 22) + [JobYield(0, 0)]
        self.assertFalse(yield_dropped(hist)[0])


class BreakerTests(unittest.TestCase):
    def test_opens_after_the_threshold_and_not_before(self):
        state = breaker.State()
        for i in range(breaker.FAILURE_THRESHOLD - 1):
            state = breaker.step(state, False, 100.0 + i)
            self.assertEqual(breaker.status(state, 101.0), "closed")
        state = breaker.step(state, False, 200.0)
        self.assertEqual(breaker.status(state, 201.0), "open")
        self.assertFalse(breaker.may_try(state, 201.0)[0])

    def test_one_success_resets_the_count(self):
        state = breaker.State()
        for _ in range(4):
            state = breaker.step(state, False, 1.0)
        state = breaker.step(state, True, 2.0)
        self.assertEqual(state, breaker.State())

    def test_half_open_gives_a_single_trial_then_closes_or_reopens(self):
        state = breaker.State(5, 100.0)
        later = 100.0 + breaker.COOLDOWN_SECONDS + 1
        self.assertEqual(breaker.status(state, later), "half_open")
        ok, state = breaker.may_try(state, later)
        self.assertTrue(ok)
        self.assertFalse(breaker.may_try(state, later + 1)[0])  # the trial is taken
        self.assertEqual(breaker.step(state, True, later + 2), breaker.State())
        reopened = breaker.step(state, False, later + 2)
        self.assertEqual(breaker.status(reopened, later + 3), "open")

    def test_our_own_limits_do_not_count_against_the_provider(self):
        for code in ("not_permitted", "provider_budget", "quota_exceeded"):
            self.assertFalse(breaker.counts_against_provider(code))
        self.assertTrue(breaker.counts_against_provider("source_error"))
        self.assertTrue(breaker.counts_against_provider(None))


class GroupingTests(unittest.TestCase):
    types = {"C-places": "google_places_api", "C-smart": "multi_source"}
    campaigns = {"D1": {"campaign_name": "Dhaka pharmacies", "source_connector": "C-places"},
                 "D2": {"campaign_name": "Smart run", "source_connector": "C-smart"}}
    prospects = [
        {"discovery_campaign": "D1", "source_connector": "C-places", "contactability": "Contactable",
         "qualification_status": "Qualified", "review_status": "Approved", "crm_lead": "L1"},
        {"discovery_campaign": "D1", "source_connector": "C-places", "contactability": "No Contact Channel",
         "qualification_status": "", "review_status": "Pending", "crm_lead": None},
        {"discovery_campaign": "D2", "source_connector": "C-smart", "contactability": "Contactable",
         "qualification_status": "Qualified", "review_status": "Pending", "crm_lead": None},
        {"discovery_campaign": None, "source_connector": None, "source_type": "manual_import"},
    ]
    jobs = [{"discovery_campaign": "D1", "progress_done": 4, "retry_count": 1, "created_count": 2, "duplicate_count": 3},
            {"discovery_campaign": "D2", "progress_done": 2, "retry_count": 0, "created_count": 1, "duplicate_count": 0}]

    def rows(self, by="source", costs=None):
        return {r["key"]: r for r in aggregate.build_rows(
            self.prospects, self.jobs, self.campaigns, self.types, {"L1"},
            {"google_places": 0.02} if costs is None else costs, by)}

    def test_source_row_counts_and_cost(self):
        row = self.rows()["google_places_api"]
        self.assertEqual((row["leads"], row["contactable"], row["qualified"], row["approved"], row["won"]), (2, 1, 1, 1, 1))
        self.assertEqual((row["queries"], row["requests"], row["results"], row["duplicates"]), (4, 5, 5, 3))
        self.assertEqual(row["duplicate_rate"], 60.0)
        self.assertEqual(row["cost"], 0.1)
        self.assertEqual(row["cost_per_lead"], 0.05)       # 0.10 / 2 created
        self.assertEqual(row["cost_per_qualified"], 0.1)   # 0.10 / 1 qualified
        self.assertEqual(row["contact_rate"], 50.0)

    def test_unknown_unit_cost_is_none_not_zero(self):
        row = self.rows()["multi_source"]
        self.assertIsNone(row["cost"])
        self.assertIsNone(row["cost_per_lead"])

    def test_a_blended_cost_can_be_set_for_smart_sources(self):
        row = self.rows(costs={"multi_source": 0.05})["multi_source"]
        self.assertEqual(row["cost"], 0.1)

    def test_prospects_without_a_connector_fall_back_to_their_source_type(self):
        self.assertIn("manual_import", self.rows())

    def test_by_campaign_uses_the_campaign_name(self):
        rows = self.rows("campaign")
        self.assertEqual(rows["D1"]["label"], "Dhaka pharmacies")
        self.assertIn(aggregate.NO_CAMPAIGN, rows)

    def test_totals_add_up_and_hide_cost_when_any_part_is_unknown(self):
        rows = aggregate.build_rows(self.prospects, self.jobs, self.campaigns, self.types, {"L1"}, {"google_places": 0.02})
        total = aggregate.totals(rows)
        self.assertEqual(total["leads"], 4)
        self.assertIsNone(total["cost"])  # Smart Sources has no price, so the total is unknown too


if __name__ == "__main__":
    unittest.main()
