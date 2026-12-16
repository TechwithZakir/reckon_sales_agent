"""CA1: report maths and CSV safety (pure)."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.conversations import reports as R  # noqa: E402
from reckon_sales_agent.conversations import retention  # noqa: E402

T0 = datetime(2026, 12, 1, 9, 0)


def row(first=None, solved=None, status="Open", sla="None", **kw):
    r = {"created": T0, "first_reply_at": T0 + timedelta(minutes=first) if first is not None else None,
         "resolved_on": T0 + timedelta(minutes=solved) if solved is not None else None, "status": status, "sla_state": sla}
    r.update(kw)
    return r


class Maths(unittest.TestCase):
    def test_percentile_nearest_rank(self):
        values = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
        self.assertEqual(R.percentile(values, 90), 90)
        self.assertEqual(R.percentile(values, 50), 50)
        self.assertEqual(R.percentile(values, 100), 100)
        self.assertEqual(R.percentile([5], 90), 5)
        self.assertIsNone(R.percentile([], 90))

    def test_median(self):
        self.assertEqual(R.median([3, 1, 2]), 2)
        self.assertEqual(R.median([1, 2, 3, 4]), 2.5)
        self.assertIsNone(R.median([]))

    def test_summarise(self):
        rows = [row(10, 100, "Resolved", "Ok"), row(30, 200, "Resolved", "Breached"), row(None, None, "Open", "At risk"),
                row(20, None, "Pending", "None")]
        s = R.summarise(rows)
        self.assertEqual(s["total"], 4)
        self.assertEqual(s["resolved"], 2)
        self.assertEqual(s["by_status"], {"Resolved": 2, "Open": 1, "Pending": 1})
        self.assertEqual(s["first_response_minutes"], {"median": 20, "p90": 30, "count": 3})
        self.assertEqual(s["resolution_minutes"]["median"], 150)
        self.assertEqual(s["sla"], {"judged": 3, "met": 2, "hit_rate": 66.7})

    def test_summarise_empty_and_bad_times(self):
        s = R.summarise([])
        self.assertEqual(s["total"], 0)
        self.assertIsNone(s["sla"]["hit_rate"])
        backwards = row(None, None)
        backwards["first_reply_at"] = T0 - timedelta(minutes=5)
        self.assertEqual(R.summarise([backwards])["first_response_minutes"]["count"], 0)

    def test_volume_by_day(self):
        rows = [row(created=T0), {"created": T0 + timedelta(days=1)}, {"created": T0 + timedelta(hours=2)}, {"created": None}]
        rows[0]["created"] = T0
        self.assertEqual(R.volume_by_day(rows), [{"day": "2026-12-01", "count": 2}, {"day": "2026-12-02", "count": 1}])

    def test_csat_summary_ignores_out_of_range(self):
        s = R.csat_summary([5, 4, 4, 0, 9, 1])
        self.assertEqual(s["count"], 4)
        self.assertEqual(s["average"], 3.5)
        self.assertEqual(s["distribution"], {"1": 1, "2": 0, "3": 0, "4": 2, "5": 1})
        self.assertIsNone(R.csat_summary([])["average"])

    def test_group_rows(self):
        rows = [row(10, 100, "Resolved", "Ok", assigned_to="a", labels_text="Billing, vip"),
                row(30, None, "Open", "Breached", assigned_to="a", labels_text=""),
                row(None, None, "Open", "None", assigned_to=None, labels_text="Billing")]
        by_agent = R.group_rows(rows, "agent")
        self.assertEqual([g["key"] for g in by_agent], ["a", "(none)"])
        self.assertEqual(by_agent[0]["total"], 2)
        by_label = {g["key"]: g["total"] for g in R.group_rows(rows, "label")}
        self.assertEqual(by_label, {"Billing": 2, "vip": 1, "(no label)": 1})


class Csv(unittest.TestCase):
    def test_formula_cells_are_neutralised(self):
        out = R.csv_rows([{"name": "=HYPERLINK(\"x\")", "note": "+1", "a": "-2", "b": "@sum", "ok": "plain", "n": 5}])
        self.assertEqual(out[0], ["name", "note", "a", "b", "ok", "n"])
        self.assertEqual(out[1][:4], ["'=HYPERLINK(\"x\")", "'+1", "'-2", "'@sum"])
        self.assertEqual(out[1][4:], ["plain", "5"])

    def test_tab_and_return_prefix(self):
        out = R.csv_rows([{"a": "\tx", "b": "\rx"}])
        self.assertTrue(out[1][0].startswith("'") and out[1][1].startswith("'"))

    def test_columns_union_and_empty(self):
        out = R.csv_rows([{"a": 1}, {"b": True, "a": None}])
        self.assertEqual(out, [["a", "b"], ["1", ""], ["", "yes"]])
        self.assertEqual(R.csv_rows([]), [])


class Retention(unittest.TestCase):
    def test_cutoff(self):
        now = datetime(2026, 12, 14)
        self.assertIsNone(retention.cutoff(now, 0))
        self.assertIsNone(retention.cutoff(now, -3))
        self.assertEqual(retention.cutoff(now, 24), now - timedelta(days=720))


class HoursAndTrend(unittest.TestCase):
    def test_busiest_hours_counts_per_local_hour(self):
        rows = [{"created": datetime(2026, 12, 1, 9, 5)}, {"created": datetime(2026, 12, 1, 9, 50)},
                {"created": datetime(2026, 12, 1, 23, 0)}, {"created": None}]
        out = R.busiest_hours(rows)
        self.assertEqual(len(out), 24)
        self.assertEqual(out[9]["count"], 2)
        self.assertEqual(out[23]["count"], 1)
        self.assertEqual(sum(x["count"] for x in out), 3)
        shifted = R.busiest_hours(rows, lambda d: d + timedelta(hours=6))
        self.assertEqual(shifted[15]["count"], 2)
        self.assertEqual(shifted[5]["count"], 1)  # 23:00 + 6h rolls to 05:00 next day

    def test_busiest_hours_empty_is_all_zero(self):
        self.assertEqual(sum(x["count"] for x in R.busiest_hours([])), 0)

    def test_csat_trend_averages_per_day_and_skips_bad_ratings(self):
        pairs = [(datetime(2026, 12, 1, 8), 5), (datetime(2026, 12, 1, 20), 3), (datetime(2026, 12, 3, 8), 4),
                 (datetime(2026, 12, 3, 9), 0), (datetime(2026, 12, 3, 9), 9), (None, 5)]
        self.assertEqual(R.csat_trend(pairs), [{"day": "2026-12-01", "average": 4.0, "count": 2},
                                              {"day": "2026-12-03", "average": 4.0, "count": 1}])
        self.assertEqual(R.csat_trend([]), [])

    def test_no_message_text_in_the_new_figures(self):
        out = R.busiest_hours([{"created": T0, "body": "secret"}])
        self.assertNotIn("secret", str(out))


if __name__ == "__main__":
    unittest.main()
