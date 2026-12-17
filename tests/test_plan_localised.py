"""Home plan lines that carry a count are translated from their "{0}" template (the pure part, no Frappe)."""
import csv
import pathlib
import unittest

from reckon_sales_agent.agents import orchestrator as o

ROOT = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent"


def fake_bn(rows):
    return lambda text: rows.get(text, text)


class LocalizeTests(unittest.TestCase):
    def test_count_goes_into_the_template_row(self):
        tr = fake_bn({"{0} lead(s) need your decision.": "{0}টি লিডে সিদ্ধান্ত দরকার।"})
        self.assertEqual(o.localize("24 lead(s) need your decision.", "24 leads need your decision.", tr), "24টি লিডে সিদ্ধান্ত দরকার।")

    def test_two_numbers_keep_their_order(self):
        tr = fake_bn({"{0} of {1} done": "{1}টির মধ্যে {0}টি শেষ"})
        self.assertEqual(o.localize("3 of 9 done", "3 of 9 done", tr), "9টির মধ্যে 3টি শেষ")

    def test_without_a_row_the_plural_fixed_english_stands(self):
        self.assertEqual(o.localize("1 lead(s) need you", "1 lead needs you", fake_bn({})), "1 lead needs you")

    def test_plan_steps_carry_the_raw_wording_but_not_in_the_payload(self):
        steps = o.plan({"pending_human": 1, "brief_status": "Approved", "has_profile": True, "sources_ready": True})
        step = next(s for s in steps if s.key == "review")
        self.assertIn("lead(s)", step.raw_detail)
        self.assertEqual(step.detail, "1 lead needs your decision.")
        self.assertNotIn("raw_detail", step.as_dict())
        said = o.shown(step, fake_bn({"{0} lead(s) need your decision.": "{0}টি লিড"}))
        self.assertEqual(said.detail, "1টি লিড")

    def test_staged_rows_exist_for_the_home_plan_lines(self):
        have = set()
        for name in ("bn.csv", "sa_r4_bn.csv"):
            with open(ROOT / "translations" / name, encoding="utf-8", newline="") as fh:
                have |= {r[0] for r in csv.reader(fh) if r}
        for en in ("{0} lead(s) need your decision.", "Moved a post to a new time", "Created a post", "Booked a meeting"):
            self.assertIn(en, have)

    def test_every_activity_label_has_a_bangla_row(self):
        import re

        js = (ROOT / "reckon_sales_agent/page/sales_agent/sales_agent.js").read_text("utf-8")
        block = js[js.index("const ACTIONS"):js.index("const label")]
        have = set()
        for name in ("bn.csv", "sa_r4_bn.csv"):
            with open(ROOT / "translations" / name, encoding="utf-8", newline="") as fh:
                have |= {r[0] for r in csv.reader(fh) if r}
        missing = [m for m in re.findall(r'__\("((?:[^"\\]|\\.)*)"\)', block) if m not in have]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
