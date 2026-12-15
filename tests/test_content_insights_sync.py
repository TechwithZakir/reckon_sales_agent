"""Scheduled insights pull: due logic, grouping, idempotent rows, isolation, failures without secrets."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.content_studio import insights_sync as s  # noqa: E402
from reckon_sales_agent.content_studio.fakes import FakeChannelInsights  # noqa: E402
from reckon_sales_agent.content_studio.ports import MetricRow as PortRow  # noqa: E402

NOW = datetime(2026, 12, 14, 10, 30, 15)


def var(name="V1", company="A", account="acc1", post="p1", hours=5, last=None, channel="facebook"):
    return s.DueVariant(company, name, channel, account, post, NOW - timedelta(hours=hours),
                        None if last is None else NOW - timedelta(hours=last))


class Repo:
    def __init__(self, variants):
        self.variants, self.stored = variants, []

    def published_variants(self):
        return self.variants

    def store(self, company, rows):
        self.stored.append((company, rows))
        return {"created": len(rows), "updated": 0}


class Insights(FakeChannelInsights):
    def __init__(self, *a, fail_for=(), **k):
        super().__init__(*a, **k)
        self.fail_for, self.calls = set(fail_for), []

    def fetch_metrics(self, company, account, ids):
        self.calls.append((company, account, list(ids)))
        if account in self.fail_for:
            raise RuntimeError("HTTP 401 https://graph.example/x?access_token=SECRET")
        return super().fetch_metrics(company, account, ids)


def row(post, likes=3):
    return PortRow(variant=post, channel="facebook", captured_at=0.0, likes=likes, impressions=10)


class DueTests(unittest.TestCase):
    def test_new_post_every_three_hours(self):
        self.assertTrue(s.is_due(var(last=None), NOW))
        self.assertFalse(s.is_due(var(last=1), NOW))
        self.assertTrue(s.is_due(var(last=3), NOW))

    def test_older_posts_are_read_less_and_very_old_never(self):
        self.assertFalse(s.is_due(var(hours=24 * 5, last=10), NOW))
        self.assertTrue(s.is_due(var(hours=24 * 5, last=25), NOW))
        self.assertFalse(s.is_due(var(hours=24 * 31, last=None), NOW))

    def test_plan_groups_by_company_and_account_and_counts_skips(self):
        vs = [var("V1"), var("V2", post="p2"), var("V3", company="B", account="acc2", post="p3"),
              var("V4", post=""), var("V5", channel="x", post="p5")]
        groups, skipped = s.plan(vs, NOW, lambda c: c == "facebook")
        self.assertEqual(sorted(groups), [("A", "acc1"), ("B", "acc2")])
        self.assertEqual(len(groups[("A", "acc1")]), 2)
        self.assertEqual(skipped, {"no_post_id_or_account": 1, "channel_has_no_insights": 1})


class RunTests(unittest.TestCase):
    def test_stores_rows_keyed_by_variant_with_hour_cut(self):
        ins = Insights()
        ins.metrics["p1"] = row("p1", likes=7)
        repo = Repo([var()])
        rep = s.run(repo, ins, NOW)
        (company, rows), = repo.stored
        self.assertEqual((company, rep.read, rep.stored), ("A", 1, 1))
        self.assertEqual((rows[0].variant, rows[0].likes, rows[0].source), ("V1", 7, "api"))
        self.assertEqual(rows[0].captured_at, datetime(2026, 12, 14, 10, 0, 0))

    def test_same_hour_gives_same_key_so_a_rerun_is_idempotent(self):
        ins = Insights()
        ins.metrics["p1"] = row("p1")
        a = s.to_store_rows([row("p1")], {"p1": var()}, NOW)[0]
        b = s.to_store_rows([row("p1")], {"p1": var()}, NOW + timedelta(minutes=20))[0]
        self.assertEqual(s.m.metric_key("A", a.variant, a.captured_at, a.source),
                         s.m.metric_key("A", b.variant, b.captured_at, b.source))

    def test_unknown_post_ids_and_negative_numbers_are_dropped_or_clamped(self):
        rows = s.to_store_rows([row("zzz"), row("p1", likes=-5)], {"p1": var()}, NOW)
        self.assertEqual([(r.variant, r.likes) for r in rows], [("V1", 0)])

    def test_each_account_is_asked_only_for_its_own_posts(self):
        ins = Insights()
        s.run(Repo([var("V1"), var("V2", company="B", account="acc2", post="p2")]), ins, NOW)
        self.assertEqual(sorted(ins.calls), [("A", "acc1", ["p1"]), ("B", "acc2", ["p2"])])

    def test_one_failing_account_does_not_stop_the_rest_and_leaks_nothing(self):
        ins = Insights(fail_for=["acc1"])
        ins.metrics["p2"] = row("p2")
        repo = Repo([var("V1"), var("V2", company="B", account="acc2", post="p2")])
        rep = s.run(repo, ins, NOW)
        self.assertEqual(rep.stored, 1)
        (f,) = rep.failures
        self.assertEqual(f["message"], s.PLAIN_FAILURE)
        self.assertNotIn("SECRET", str(rep.failures))

    def test_batches_of_twenty(self):
        ins = Insights()
        s.run(Repo([var(f"V{i}", post=f"p{i}") for i in range(45)]), ins, NOW)
        self.assertEqual([len(c[2]) for c in ins.calls], [20, 20, 5])

    def test_unsupported_channel_makes_no_call(self):
        ins = Insights(supported=("facebook",))
        rep = s.run(Repo([var(channel="tiktok")]), ins, NOW)
        self.assertEqual(ins.calls, [])
        self.assertEqual(rep.skipped, {"channel_has_no_insights": 1})


class WiringTests(unittest.TestCase):
    def test_store_goes_through_the_company_scoped_store(self):
        src = (Path(__file__).parents[1] / "reckon_sales_agent/content_studio/insights_sync.py").read_text(encoding="utf-8")
        self.assertIn("FrappeMetricStore(company)", src)


if __name__ == "__main__":
    unittest.main()
