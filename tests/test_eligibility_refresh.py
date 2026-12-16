"""Eligibility refresh: pure decision, plain reasons, changed-field detection, Bangla file placeholders."""
import csv
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))


class RefreshTests(unittest.TestCase):
    def setUp(self):
        f = types.ModuleType("frappe")
        f._ = lambda s: s
        p = mock.patch.dict(sys.modules, {"frappe": f})
        p.start()
        self.addCleanup(p.stop)
        sys.modules.pop("reckon_sales_agent.campaigns.eligibility_refresh", None)
        from reckon_sales_agent.campaigns import eligibility_refresh as m
        self.m = m

    def test_active_becomes_ineligible(self):
        plan = self.m.decide("Active", False, "Marked do-not-contact.")
        self.assertEqual(plan["action"], "deactivate")
        self.assertIn("asked not to be contacted", plan["reason"])

    def test_ineligible_reactivates_when_reachable(self):
        self.assertEqual(self.m.decide("Ineligible", True, "Reachable by Email: ok")["action"], "reactivate")

    def test_ineligible_stays_but_reason_updates(self):
        self.assertEqual(self.m.decide("Ineligible", False, "Prospect is not approved.")["action"], "note")

    def test_frozen_and_eligible_untouched(self):
        for status in ("Completed", "Stopped", "Converted", "Holdout"):
            self.assertEqual(self.m.decide(status, False, "x")["action"], "none")
        self.assertEqual(self.m.decide("Active", True, "Reachable by Email: ok")["action"], "none")

    def test_unknown_reason_kept_and_capped(self):
        out = self.m.plain_reason("Email: no address. " + "x" * 400)
        self.assertIn("no address", out)
        self.assertLessEqual(len(self.m.decide("Active", False, "y" * 500)["reason"]), 300)

    def test_changed_fields(self):
        before = {"review_status": "Pending", "email": "a@x.example", "phone": ""}
        after = {"review_status": "Approved", "email": "a@x.example", "phone": None}
        self.assertEqual(self.m.changed_fields(before, after), ["review_status"])

    def test_bangla_placeholders_match(self):
        rows = list(csv.reader(open(ROOT / "reckon_sales_agent/translations/leadelig_bn.csv", encoding="utf-8")))
        self.assertGreaterEqual(len(rows), 8)
        for en, bn in rows:
            self.assertEqual(en.count("{0}"), bn.count("{0}"), en)


if __name__ == "__main__":
    unittest.main()
