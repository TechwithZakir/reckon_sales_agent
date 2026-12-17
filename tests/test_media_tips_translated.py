"""Sales Analytics advice lines from media facts go through a translator; the rule code stays pure."""
import pathlib
import unittest

from reckon_sales_agent.agents import analytics_media as am

ROOT = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent"


class TipTests(unittest.TestCase):
    def test_translator_receives_template_and_numbers(self):
        seen = []

        def tr(template, *args):
            seen.append((template, args))
            return template.format(*args)

        m = am.MediaAnalytics(days=30, usage=(), waits=am.ApprovalWaits(0, 0.0, 0.0, 3, 70.0),
                              jobs=am.JobOutcomes(0, 0, {}), approved_assets=0, monthly_limit=5.0)
        out = am.media_recommendations(m, tr)
        self.assertEqual(len(out), 1)
        self.assertEqual(seen[0][1], (3, 70))
        self.assertIn("{0} creative(s) are waiting", seen[0][0])
        self.assertIn("3 creative(s)", out[0])

    def test_default_stays_plain_english(self):
        self.assertEqual(am._plain("{0} of {1}", 1, 2), "1 of 2")

    def test_bangla_rows_keep_their_placeholders(self):
        import csv
        for en, bn in csv.reader((ROOT / "translations" / "leadfix_bn.csv").open(encoding="utf-8")):
            for n in range(3):
                token = "{" + str(n) + "}"
                self.assertEqual(token in en, token in bn, en)

    def test_job_label_and_status_are_translated_on_the_page(self):
        js = (ROOT / "reckon_sales_agent/page/capture_studio/capture_studio.js").read_text("utf-8")
        self.assertIn("e(__(j.label))", js)
        self.assertIn("e(__(j.status))", js)


if __name__ == "__main__":
    unittest.main()
