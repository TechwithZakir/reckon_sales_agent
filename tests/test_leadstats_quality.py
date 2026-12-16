"""LA-ANA: source quality maths (pure) and the API surface rules for get_source_quality."""
import csv
import pathlib
import re
import unittest

from reckon_sales_agent.leadstats import sourcequality as sq

APP = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent"


def p(status="Pending", email=None, email_status=None, phone=None, connector="C1"):
    return {"source_connector": connector, "review_status": status, "email": email, "email_status": email_status,
            "phone": phone}


class VerdictTests(unittest.TestCase):
    def test_small_sample_is_too_few_even_with_perfect_rate(self):
        self.assertEqual(sq.verdict(19, 19, 0)["code"], "too_few")

    def test_unreviewed(self):
        self.assertEqual(sq.verdict(50, 0, 0)["code"], "unreviewed")

    def test_bands(self):
        self.assertEqual(sq.verdict(40, 30, 10)["code"], "keep")
        self.assertEqual(sq.verdict(40, 10, 30)["code"], "mixed")
        self.assertEqual(sq.verdict(40, 2, 30)["code"], "drop")


class BuildTests(unittest.TestCase):
    def test_counts_and_rates(self):
        rows = sq.build_quality(
            [p("Approved", "a@x.com", "Valid", "1"), p("Rejected", "b@x.com", "Risky"), p("Merged"), p()],
            {"C1": "brave"}, {"brave": 6}, {"brave": 2})
        r = rows[0]
        self.assertEqual((r["found"], r["approved"], r["rejected"], r["duplicates"]), (3, 1, 1, 3))
        self.assertEqual((r["valid_email"], r["has_phone"]), (1, 1))
        self.assertEqual(r["approval_rate"], 50.0)
        self.assertEqual(r["units_per_approved"], 6.0)
        self.assertEqual(r["verdict"], "too_few")
        self.assertEqual(r["verdict_args"], [3, 20])

    def test_zero_approved_and_missing_ledger_give_none(self):
        r = sq.build_quality([p("Rejected")], {"C1": "brave"}, {})[0]
        self.assertIsNone(r["units"])
        self.assertIsNone(r["units_per_approved"])
        self.assertEqual(r["approval_rate"], 0.0)
        r = sq.build_quality([p()], {"C1": "brave"}, {"brave": 4})[0]
        self.assertIsNone(r["approval_rate"])
        self.assertIsNone(r["units_per_approved"])

    def test_ledger_only_source_and_empty(self):
        rows = sq.build_quality([], {}, {"google": 3})
        self.assertEqual(rows[0]["found"], 0)
        self.assertEqual(rows[0]["units"], 3)
        self.assertEqual(sq.build_quality([], {}, {}), [])
        self.assertEqual(sq.totals([])["found"], 0)

    def test_units_by_source_skips_untraceable_rows(self):
        out = sq.units_by_source(
            [{"reference_name": "J1", "quantity": 5}, {"reference_name": "J1", "quantity": 2},
             {"reference_name": "J9", "quantity": 9}, {"reference_name": None, "quantity": 1}],
            {"J1": "K1"}, {"K1": "brave"})
        self.assertEqual(out, {"brave": 7})

    def test_totals_units_unknown_when_no_rows_have_them(self):
        rows = sq.build_quality([p("Approved")], {"C1": "brave"}, {})
        self.assertIsNone(sq.totals(rows)["units"])


class SurfaceTests(unittest.TestCase):
    def test_api_function_rules(self):
        src = (APP / "api_v1_leadstats.py").read_text("utf-8")
        body = src.split("def get_source_quality", 1)[1].split("@frappe.whitelist", 1)[0]
        self.assertIn("_require_viewer()", body)
        self.assertIn("current_company()", body)
        self.assertNotIn("company:", src.split("def get_source_quality")[1].split(")")[0])

    def test_bangla_placeholders_match(self):
        js = (APP / "reckon_sales_agent/page/sales_analytics/sales_analytics.js").read_text("utf-8")
        src = (APP / "leadstats/sourcequality.py").read_text("utf-8")
        with open(APP / "translations/leadana_bn.csv", encoding="utf-8", newline="") as f:
            bn = {r[0]: r[1] for r in csv.reader(f)}
        for text in re.findall(r'"text": "([^"]+)"', src) + re.findall(r'__\("([^"]+)"\)', js.split("render_quality(q) {")[1].split("stat tiles")[0]):
            if text == "Source":  # already in bn.csv
                continue
            self.assertIn(text, bn, text)
            self.assertEqual(sorted(re.findall(r"\{\d\}", text)), sorted(re.findall(r"\{\d\}", bn[text])), text)

    def test_card_is_wired_into_the_source_tab(self):
        """The card was built but never shown on erpdev: it needs a container and a call to the API."""
        js = (APP / "reckon_sales_agent/page/sales_analytics/sales_analytics.js").read_text("utf-8")
        self.assertIn('class="sad-card sad-quality"', js)
        self.assertIn('call("get_source_quality"', js)
        self.assertIn("this.render_quality(q)", js)


    def test_advice_names_the_counts_behind_the_percentage(self):
        row = sq.finish({"found": 45, "approved": 4, "rejected": 0, "units": None})
        self.assertEqual(row["verdict"], "keep")
        self.assertIn("{1} of {2}", row["verdict_text"])
        self.assertEqual(row["verdict_args"], [100.0, 4, 4])


if __name__ == "__main__":
    unittest.main()
