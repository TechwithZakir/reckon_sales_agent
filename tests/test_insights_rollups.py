"""Performance rollups: per post, per channel, week over week, freshness, partial numbers, and the idempotent hourly job."""
import unittest
from datetime import datetime, timedelta

from reckon_sales_agent.content_studio import insights_sync as sync
from reckon_sales_agent.content_studio import metrics as m
from reckon_sales_agent.content_studio.ports import MetricRow as PortRow

NOW = datetime(2026, 12, 16, 10, 0)            # naive UTC, a Wednesday


def r(variant, posted, channel="facebook", captured=None, source="api", **counts):
    return m.MetricRow(variant, channel, captured or NOW - timedelta(hours=1), posted, source=source, title=f"T {variant}", **counts)


class PerPostTests(unittest.TestCase):
    def test_newest_first_and_missing_numbers_are_named(self):
        rows = [r("a", NOW - timedelta(days=3), likes=5, reach=100), r("b", NOW - timedelta(days=1), likes=2, impressions=40),
                r("c", NOW - timedelta(days=2), likes=9)]
        posts = m.per_post(rows)
        self.assertEqual([p["variant"] for p in posts], ["b", "c", "a"])
        by = {p["variant"]: p for p in posts}
        self.assertEqual(by["a"]["not_reported"], ["impressions"])
        self.assertEqual(by["b"]["not_reported"], ["reach"])
        self.assertFalse(by["c"]["rate_known"])
        self.assertEqual(by["c"]["not_reported"], ["impressions", "reach"])

    def test_snapshot_count_and_limit(self):
        rows = [r("a", NOW, reach=10, captured=NOW - timedelta(hours=h)) for h in (1, 5, 9)] + [r(f"x{i}", NOW, reach=1) for i in range(60)]
        posts = m.per_post(rows, 5)
        self.assertEqual(len(posts), 5)
        self.assertEqual(next(p for p in m.per_post(rows, 100) if p["variant"] == "a")["snapshots"], 3)


class ChannelPartialTests(unittest.TestCase):
    def test_a_channel_that_reports_no_views_has_an_unknown_rate_not_a_zero_rate(self):
        rows = [r("a", NOW, "linkedin", likes=4), r("b", NOW, "linkedin", likes=6), r("c", NOW, "x", likes=3, reach=30)]
        channels = {c["channel"]: c for c in m.channel_comparison(rows)}
        self.assertFalse(channels["linkedin"]["rate_known"])
        self.assertEqual(channels["linkedin"]["engagement"], 10)
        self.assertTrue(channels["x"]["rate_known"])
        notes = m.coverage_notes(rows)
        self.assertEqual(len(notes), 1)
        self.assertIn("Linkedin did not report views", notes[0])

    def test_unseen_posts_do_not_drag_the_rate_down(self):
        rows = [r("a", NOW, reach=100, likes=10), r("b", NOW, likes=50)]
        self.assertEqual(m.summary(rows)["engagement_rate"], 0.1)
        self.assertEqual(m.summary(rows)["engagement"], 60)
        self.assertIn("no views yet", m.coverage_notes(rows)[0])

    def test_reported_fields(self):
        self.assertEqual(m.reported_fields([r("a", NOW, reach=1, saves=2)]), ["reach", "saves"])


class WeeklyTests(unittest.TestCase):
    def week(self, offset_weeks, n, likes=10, reach=100, prefix="w"):
        monday = datetime(2026, 12, 14) - timedelta(weeks=offset_weeks)          # Dhaka Monday 00:00 is 18:00 UTC Sunday
        return [r(f"{prefix}{offset_weeks}{i}", monday + timedelta(days=1, hours=i), likes=likes, reach=reach) for i in range(n)]

    def test_change_between_the_last_two_full_weeks(self):
        rows = self.week(2, 3, likes=10) + self.week(1, 3, likes=15)
        out = m.week_over_week(rows, NOW)
        self.assertEqual(len(out["weeks"]), 6)
        self.assertTrue(out["weeks"][-1]["in_progress"])
        self.assertEqual(out["change"]["engagement_pct"], 50.0)
        self.assertEqual(out["change"]["rate_points"], 5.0)
        self.assertEqual(out["message"], "")

    def test_not_enough_posts_gives_a_message_not_a_made_up_change(self):
        out = m.week_over_week(self.week(2, 3) + self.week(1, 1), NOW)
        self.assertIsNone(out["change"])
        self.assertIn("not enough posts", out["message"])

    def test_no_data_at_all(self):
        out = m.week_over_week([], NOW)
        self.assertEqual((out["change"], len(out["weeks"])), (None, 6))
        self.assertTrue(all(w["posts"] == 0 for w in out["weeks"]))

    def test_zero_baseline_has_no_percentage(self):
        out = m.week_over_week(self.week(2, 2, likes=0, reach=0) + self.week(1, 2, likes=5), NOW)
        self.assertIsNone(out["change"]["engagement_pct"])

    def test_weeks_start_on_monday_in_dhaka(self):
        sunday_night_utc = datetime(2026, 12, 13, 19, 0)          # Monday 01:00 in Dhaka: the week of the 14th
        out = m.week_over_week([r("late", sunday_night_utc, reach=10, likes=1)], NOW)
        self.assertEqual([w["posts"] for w in out["weeks"]][-1], 1)


class FreshnessTests(unittest.TestCase):
    def test_no_rows(self):
        out = m.freshness([], NOW)
        self.assertEqual((out["has_data"], out["stale"]), (False, False))
        self.assertIn("no numbers yet", out["message"])

    def test_recent_api_numbers_are_fresh(self):
        out = m.freshness([r("a", NOW, reach=1)], NOW)
        self.assertEqual((out["stale"], out["message"], out["age_hours"]), (False, "", 1))

    def test_old_api_numbers_are_stale_with_a_plain_message(self):
        out = m.freshness([r("a", NOW, reach=1, captured=NOW - timedelta(days=4))], NOW)
        self.assertTrue(out["stale"])
        self.assertIn("4 days old", out["message"])

    def test_imported_numbers_are_stale_only_after_two_weeks(self):
        csv_rows = [r("a", NOW, reach=1, source="csv", captured=NOW - timedelta(days=10))]
        self.assertFalse(m.freshness(csv_rows, NOW)["stale"])
        out = m.freshness([r("a", NOW, reach=1, source="csv", captured=NOW - timedelta(days=20))], NOW)
        self.assertTrue(out["stale"])
        self.assertIn("imported 20 days ago", out["message"])


class BestTimeMinimumTests(unittest.TestCase):
    def test_nineteen_posts_is_not_enough_and_twenty_is(self):
        def posts(n):
            return [r(f"p{i}", datetime(2026, 11, 1, 14) + timedelta(days=i), likes=5, reach=100) for i in range(n)]

        self.assertEqual(m.best_times(posts(19), ["facebook"])[0]["basis"], "general")
        self.assertEqual(m.best_times(posts(20), ["facebook"])[0]["basis"], "own")

    def test_posts_without_a_post_time_do_not_count(self):
        rows = [m.MetricRow(f"p{i}", "facebook", NOW, None, likes=1, reach=10) for i in range(30)]
        self.assertEqual(m.best_times(rows, ["facebook"])[0]["basis"], "general")


# ---- the hourly job -------------------------------------------------------------------------------------------

class Repo:
    def __init__(self, variants):
        self.variants, self.rows = variants, {}

    def published_variants(self):
        return list(self.variants)

    def store(self, company, rows):
        created = updated = 0
        for row in rows:
            key = (company, m.metric_key(company, row.variant, row.captured_at, row.source))
            updated, created = (updated + 1, created) if key in self.rows else (updated, created + 1)
            self.rows[key] = row
        return {"created": created, "updated": updated}


class Insights:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def supports(self, channel):
        return channel != "whatsapp_status"

    def fetch_metrics(self, company, account, ids):
        self.calls.append((company, account, tuple(ids)))
        if self.fail:
            raise RuntimeError("HTTP 500 https://graph.example/secret?token=abc")
        return [PortRow(i, "facebook", 0, impressions=100, reach=50, likes=7) for i in ids]


def due(name, company="A", account="acc", channel="facebook", age_days=1, last=None):
    return sync.DueVariant(company, name, channel, account, "ext-" + name, NOW - timedelta(days=age_days), last)


class HourlyJobTests(unittest.TestCase):
    def test_running_twice_in_the_same_hour_writes_the_same_rows(self):
        repo = Repo([due("v1"), due("v2")])
        sync.run(repo, Insights(), NOW)
        again = sync.run(repo, Insights(), NOW + timedelta(minutes=20))
        self.assertEqual(len(repo.rows), 2)
        self.assertEqual(again.stored, 2)                       # updated, not duplicated

    def test_a_new_hour_adds_a_snapshot_and_the_latest_one_counts(self):
        repo = Repo([due("v1")])
        sync.run(repo, Insights(), NOW)
        sync.run(repo, Insights(), NOW + timedelta(hours=4))
        self.assertEqual(len(repo.rows), 2)
        self.assertEqual(len(m.latest_per_variant(list(repo.rows.values()))), 1)

    def test_recently_read_old_posts_and_unsupported_channels_are_skipped(self):
        repo = Repo([due("fresh", last=NOW - timedelta(hours=1)), due("old", age_days=40), due("wa", channel="whatsapp_status")])
        insights = Insights()
        report = sync.run(repo, insights, NOW)
        self.assertEqual(insights.calls, [])
        self.assertEqual(report.skipped, {"not_due": 2, "channel_has_no_insights": 1})

    def test_one_failing_account_does_not_stop_the_others_and_leaks_nothing(self):
        class Mixed(Insights):
            def fetch_metrics(self, company, account, ids):
                if account == "bad":
                    raise RuntimeError("HTTP 500 https://graph.example/x?token=abc")
                return super().fetch_metrics(company, account, ids)

        repo = Repo([due("v1", account="bad"), due("v2", account="good")])
        report = sync.run(repo, Mixed(), NOW)
        self.assertEqual((report.stored, len(report.failures)), (1, 1))
        self.assertEqual(report.failures[0]["message"], sync.PLAIN_FAILURE)

    def test_negative_or_missing_numbers_from_a_channel_become_zero_not_errors(self):
        class Odd(Insights):
            def fetch_metrics(self, company, account, ids):
                return [PortRow(ids[0], "facebook", 0, impressions=-5, reach=None, likes=3)]

        repo = Repo([due("v1")])
        sync.run(repo, Odd(), NOW)
        row = next(iter(repo.rows.values()))
        self.assertEqual((row.impressions, row.reach, row.likes), (0, 0, 3))

    def test_companies_stay_separate(self):
        repo = Repo([due("v1", company="A"), due("v1", company="B")])
        insights = Insights()
        sync.run(repo, insights, NOW)
        self.assertEqual({c[0] for c in insights.calls}, {"A", "B"})
        self.assertEqual(len(repo.rows), 2)


if __name__ == "__main__":
    unittest.main()
