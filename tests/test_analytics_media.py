"""Analytics reads media usage, provider cost and approval waits, and recommends from recorded facts only (design 2.6, 4.6)."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.agents import analytics_media as am  # noqa: E402

NOW = datetime(2026, 12, 13, 12, 0)


def usage(job, status, est, act=0.0, provider="openai", model="img-1", currency="USD"):
    return {"job": job, "status": status, "provider": provider, "model": model, "estimated_cost": est,
            "actual_cost": act, "currency": currency}


class UsageTests(unittest.TestCase):
    def test_counted_spend_follows_the_ledger_rules(self):
        (u,) = am.summarise_usage([usage("J1", "Reconciled", 0.05, 0.04), usage("J2", "Reserved", 0.06),
                                   usage("J3", "Released", 0.07)])
        self.assertEqual((u.reconciled, u.reserved, u.released), (1, 1, 1))
        self.assertAlmostEqual(u.counted, 0.04 + 0.06)
        self.assertAlmostEqual(u.actual, 0.04)
        self.assertEqual(u.jobs, 2)  # a released reservation is not a job that cost anything

    def test_provider_cost_is_listed_largest_first(self):
        (u,) = am.summarise_usage([usage("J1", "Reconciled", 0.05, 0.05, "openai"),
                                   usage("J2", "Reconciled", 0.2, 0.2, "google", "veo")])
        self.assertEqual([p.provider for p in u.by_provider], ["google", "openai"])
        self.assertEqual(u.by_provider[0].jobs, 1)

    def test_currencies_are_never_added_together(self):
        usages = am.summarise_usage([usage("J1", "Reconciled", 1, 1, currency="USD"),
                                     usage("J2", "Reconciled", 100, 100, currency="BDT")])
        self.assertEqual({u.currency: u.actual for u in usages}, {"BDT": 100.0, "USD": 1.0})

    def test_no_rows_means_no_numbers_not_invented_ones(self):
        self.assertEqual(am.summarise_usage([]), ())


class WaitTests(unittest.TestCase):
    def test_decided_and_pending_waits(self):
        rows = [
            {"approval_status": "approved", "creation": NOW - timedelta(hours=10), "approved_on": NOW - timedelta(hours=6)},
            {"approval_status": "rejected", "creation": NOW - timedelta(hours=30), "decided_on": NOW - timedelta(hours=26)},
            {"approval_status": "pending_approval", "creation": NOW - timedelta(hours=50)},
            {"approval_status": "draft", "creation": NOW - timedelta(hours=5)},
        ]
        w = am.summarise_waits(rows, NOW)
        self.assertEqual((w.decided, w.avg_hours, w.max_hours), (2, 4.0, 4.0))
        self.assertEqual((w.pending, w.oldest_pending_hours), (1, 50.0))

    def test_nothing_recorded_is_zero(self):
        self.assertEqual(am.summarise_waits([], NOW), am.ApprovalWaits(0, 0.0, 0.0, 0, 0.0))


def media(**kw):
    base = dict(days=30, usage=(), waits=am.ApprovalWaits(0, 0.0, 0.0, 0, 0.0), jobs=am.JobOutcomes(0, 0, {}),
                approved_assets=0, monthly_limit=5.0)
    base.update(kw)
    return am.MediaAnalytics(**base)


class RecommendationTests(unittest.TestCase):
    def test_no_media_facts_no_media_advice(self):
        self.assertEqual(am.media_recommendations(None), [])
        self.assertEqual(am.media_recommendations(media()), [])

    def test_old_pending_approvals_are_called_out(self):
        tips = am.media_recommendations(media(waits=am.ApprovalWaits(0, 0.0, 0.0, 2, 72.0)))
        self.assertTrue(any("waiting for approval" in t and "72" in t for t in tips))

    def test_slow_average_approval(self):
        tips = am.media_recommendations(media(waits=am.ApprovalWaits(5, 30.0, 60.0, 0, 0.0)))
        self.assertTrue(any("30 hours" in t for t in tips))

    def test_many_failed_jobs(self):
        tips = am.media_recommendations(media(jobs=am.JobOutcomes(10, 4, {"failed": 4, "completed": 6})))
        self.assertTrue(any("4 of 10" in t for t in tips))

    def test_spend_near_the_limit(self):
        u = am.summarise_usage([usage("J1", "Reconciled", 4.2, 4.2)])
        tips = am.media_recommendations(media(usage=u))
        self.assertTrue(any("monthly" in t for t in tips))

    def test_cost_per_approved_creative(self):
        u = am.summarise_usage([usage(f"J{i}", "Reconciled", 0.1, 0.1) for i in range(4)])
        tips = am.media_recommendations(media(usage=u, approved_assets=2))
        self.assertTrue(any("0.20" in t for t in tips))

    def test_existing_rule_based_advice_is_kept(self):
        metrics = {"totals": {"outreach": 40}, "by_channel": {"Email": {"outreach": 40, "positive": 0}}}
        tips = am.ai_recommendations(metrics=metrics)
        self.assertTrue(any("no positive reply" in t for t in tips))

    def test_not_enough_data_message_goes_when_media_facts_exist(self):
        tips = am.ai_recommendations(media=media(waits=am.ApprovalWaits(0, 0.0, 0.0, 1, 100.0)))
        self.assertFalse(any("Not enough data" in t for t in tips))
        self.assertTrue(am.ai_recommendations())  # and with nothing at all, the honest message stays

    def test_run_facts_feed_recommendations(self):
        tips = am.ai_recommendations(runs={"total": 10, "failure_rate": 0.5,
                                           "approval_wait_seconds": {"oldest_waiting": 3 * 86400}})
        self.assertTrue(any("failure" in t for t in tips))
        self.assertTrue(any("two days" in t for t in tips))

    def test_the_view_serialises(self):
        self.assertEqual(media().as_dict()["days"], 30)


class NoMediaEditTests(unittest.TestCase):
    def test_the_reader_only_reads_the_media_records(self):
        source = (Path(__file__).parents[1] / "reckon_sales_agent" / "agents" / "analytics_media.py").read_text(encoding="utf-8")
        for write in (".insert(", ".save(", "db_set", "set_value", "frappe.delete_doc", "frappe.db.sql"):
            self.assertNotIn(write, source)


if __name__ == "__main__":
    unittest.main()
