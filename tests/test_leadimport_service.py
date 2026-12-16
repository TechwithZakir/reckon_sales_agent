"""Lead import v2 background job and preview, with Frappe stubbed (the fake site of conv_ca1_support)."""

import importlib
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))

from conv_ca1_support import Doc, World  # noqa: E402

CSV = ("Company,Email,Phone,Website,City\n"
       "Acme Ltd,sales@acme.com,01711123456,acme.com,Dhaka\n"      # row 2: new
       "Beta Foods,,,beta.com,Khulna\n"                             # row 3: new (website only)
       "Acme Again,sales@acme.com,,,\n"                             # row 4: repeat in file
       "Gamma,stop@gamma.com,,,\n"                                  # row 5: suppressed
       "Delta,dup@delta.com,,,\n"                                   # row 6: already a prospect
       "Epsilon,bad-email,,,\n"                                     # row 7: unusable
       ",x@y.co,,,\n"                                               # row 8: no name
       "Zeta,z@zeta.com,,,\n")                                      # row 9: new
OPTS = {"basis": "customers", "statement": "Customers who asked for our newsletter", "label": "Test"}


class Base(unittest.TestCase):
    def setUp(self):
        self.world = World().standard_site()
        self.world.install()
        self.addCleanup(self.world.uninstall)
        Doc.meta = SimpleNamespace(get=lambda *a, **k: [])
        self.addCleanup(lambda: delattr(Doc, "meta"))
        self.world.roles["boss@x.com"] = ["Reckon Sales Agent Manager"]
        self.svc = importlib.import_module("reckon_sales_agent.leadimport.service")
        self.limit = {"room": 1000}
        self.reserved = []
        for target, value in (("assert_entitled", lambda company: None),
                              ("remaining", lambda company, usage: self.limit["room"]),
                              ("reserve", lambda company, usage, qty, ref=None: self.reserved.append(qty))):
            patcher = patch.object(self.svc, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # one existing prospect, one do-not-contact entry
        from reckon_sales_agent.discovery.normalize import value_hash

        self.world.add("Sales Prospect", company="Acme Ltd", email="dup@delta.com", review_status="Approved")
        self.world.add("Sales Suppression Entry", company="Acme Ltd", active=1, channel="All",
                       value_hash=value_hash("Email", "stop@gamma.com"))

    def prospects(self):
        return [r for r in self.world.rows("Sales Prospect") if r.get("source_type") == "import"]

    def start(self, text=CSV, mapping=None, **opts):
        mapping = mapping or ["business_name", "email", "phone", "website", "city"]
        return self.svc.start("Acme Ltd", "boss@x.com", text, mapping, {**OPTS, **opts})


class PreviewTests(Base):
    def test_preview_counts_everything_and_saves_nothing(self):
        before = len(self.world.rows("Sales Prospect"))
        result = self.svc.preview("Acme Ltd", CSV)
        summary = result["summary"]
        self.assertEqual(result["mapping"], ["business_name", "email", "phone", "website", "city"])
        self.assertEqual((summary["total"], summary["importable"], summary["rejected"], summary["repeats"],
                          summary["duplicate_prospects"], summary["suppressed"]), (8, 3, 2, 1, 1, 1))
        self.assertEqual(summary["invalid_email"], 1)
        self.assertEqual(len(self.world.rows("Sales Prospect")), before)

    def test_preview_asks_for_a_usable_mapping(self):
        result = self.svc.preview("Acme Ltd", CSV, ["city", "", "", "", ""])
        self.assertTrue(result["problem"])
        self.assertIsNone(result["summary"])

    def test_another_companys_prospect_is_not_a_duplicate(self):
        self.world.add("Sales Prospect", company="Other Ltd", email="z@zeta.com", review_status="Approved")
        self.assertEqual(self.svc.preview("Acme Ltd", CSV)["summary"]["importable"], 3)


class JobTests(Base):
    def test_import_creates_pending_prospects_with_source_and_consent(self):
        job = self.start()
        self.assertEqual(self.world.enqueued[-1][0], "reckon_sales_agent.leadimport.service.run_job")
        self.svc.run_job(job)
        row = self.world.row("Sales Import Job", job)
        self.assertEqual(row["status"], "Done")
        self.assertIsNone(row["payload"])
        self.assertEqual((row["created"], row["skipped"], row["repeats"], row["suppressed"], row["updated"]), (3, 2, 1, 1, 1))
        made = self.prospects()
        self.assertEqual(sorted(r["business_name"] for r in made), ["Acme Ltd", "Beta Foods", "Zeta"])
        for r in made:
            self.assertEqual((r["review_status"], r["source_type"], r["company"]), ("Pending", "import", "Acme Ltd"))
            self.assertIn("Customers who asked", r["consent_source"])
            self.assertTrue(r["consent_date"])
        self.assertEqual(self.reserved, [3])

    def test_error_file_lists_every_row_left_out_with_a_reason(self):
        job = self.start()
        self.svc.run_job(job)
        problems = json.loads(self.world.row("Sales Import Job", job)["problems"])
        self.assertEqual({p["row"]: p["reason"] for p in problems},
                         {4: "Repeated in this file", 5: "On your do-not-contact list", 6: "Already in your prospects",
                          7: "Invalid email address", 8: "No company or person name"})
        text = self.svc.error_file(job)["csv"]
        self.assertIn("Gamma,stop@gamma.com", text)

    def test_unknown_company_or_lost_permission_stops_without_creating(self):
        self.world.roles["boss@x.com"] = []
        job = self.start()
        self.svc.run_job(job)
        row = self.world.row("Sales Import Job", job)
        self.assertEqual(row["status"], "Failed")
        self.assertEqual(self.prospects(), [])
        self.assertIn("can no longer import", json.loads(row["mapping"])["note"])

    def test_company_that_is_gone_creates_nothing(self):
        job = self.start()
        del self.world.tables["Company"]["Acme Ltd"]
        self.svc.run_job(job)
        self.assertEqual(self.world.row("Sales Import Job", job)["status"], "Failed")
        self.assertEqual(self.prospects(), [])

    def test_budget_stops_the_job_and_resume_finishes_it_without_duplicates(self):
        job = self.start()
        self.limit["room"] = 2
        self.svc.run_job(job)
        row = self.world.row("Sales Import Job", job)
        self.assertEqual((row["status"], row["created"]), ("Failed", 2))
        self.assertIn("monthly limit", json.loads(row["mapping"])["note"])
        self.assertTrue(row["payload"])
        self.assertTrue(self.svc.status(job)["can_resume"])
        self.limit["room"] = 100
        self.svc.resume("Acme Ltd", "boss@x.com", job)
        self.svc.run_job(job)
        row = self.world.row("Sales Import Job", job)
        self.assertEqual((row["status"], row["created"], row["skipped"], row["repeats"]), ("Done", 3, 2, 1))
        self.assertEqual(len(self.prospects()), 3)

    def test_a_crash_keeps_the_file_and_the_position(self):
        job = self.start()
        with patch.object(self.svc, "create_prospect", side_effect=RuntimeError("boom")):
            self.svc.run_job(job)
        row = self.world.row("Sales Import Job", job)
        self.assertEqual(row["status"], "Failed")
        self.assertTrue(row["payload"])
        self.svc.resume("Acme Ltd", "boss@x.com", job)
        self.svc.run_job(job)
        self.assertEqual(self.world.row("Sales Import Job", job)["status"], "Done")
        self.assertEqual(len(self.prospects()), 3)

    def test_running_a_finished_job_again_does_nothing(self):
        job = self.start()
        self.svc.run_job(job)
        self.svc.run_job(job)
        self.assertEqual(len(self.prospects()), 3)

    def test_other_company_cannot_resume_or_discard(self):
        job = self.start()
        with patch.object(self.svc, "create_prospect", side_effect=RuntimeError("boom")):
            self.svc.run_job(job)
        with self.assertRaises(sys.modules["frappe"].PermissionError):
            self.svc.resume("Other Ltd", "boss@x.com", job)
        with self.assertRaises(sys.modules["frappe"].PermissionError):
            self.svc.discard("Other Ltd", job)

    def test_statement_is_required(self):
        with self.assertRaises(sys.modules["frappe"].ValidationError):
            self.start(statement="short")

    def test_tags_are_added(self):
        job = self.start(tags="Trade Fair, VIP")
        self.svc.run_job(job)
        self.assertTrue(all("trade fair" in r["tags"] for r in self.prospects()))

    def test_people_mode_hands_over_to_the_people_import(self):
        svc = self.svc
        import_service = importlib.import_module("reckon_sales_agent.campaigns.import_service")
        with patch.object(import_service, "start", return_value="IMP-1") as started:
            out = svc.start_people("Acme Ltd", "boss@x.com", CSV, ["business_name", "email", "phone", "website", "city"],
                                   {**OPTS, "mode": "people"})
        self.assertEqual(out, "IMP-1")
        columns = started.call_args.args[3]
        self.assertEqual(columns, ["business_name", "email", "phone", "", "city"])  # website is not a People field


if __name__ == "__main__":
    unittest.main()


class StalePayloadTests(Base):
    def test_cutoff_is_seven_days_back(self):
        from datetime import datetime

        from datetime import timedelta

        with patch("frappe.utils.add_days", lambda d, n: d + timedelta(days=n), create=True):
            self.assertEqual(self.svc.stale_cutoff(datetime(2026, 12, 16, 10, 0)), datetime(2026, 12, 9, 10, 0))

    def test_only_old_failed_jobs_lose_their_file(self):
        svc = self.svc
        seen = {}
        with patch.object(svc, "stale_cutoff", lambda now: "CUT"), \
                patch.object(svc.frappe, "get_all", side_effect=lambda dt, **kw: seen.update(kw) or ["IMP-1", "IMP-2"], create=True), \
                patch.object(svc.frappe.db, "set_value", create=True) as set_value:
            self.assertEqual(svc.purge_stale_payloads(), 2)
        self.assertEqual(seen["filters"]["status"], "Failed")
        self.assertEqual(seen["filters"]["modified"][0], "<")
        self.assertEqual([c.args[:3] for c in set_value.call_args_list],
                         [("Sales Import Job", "IMP-1", "payload"), ("Sales Import Job", "IMP-2", "payload")])
