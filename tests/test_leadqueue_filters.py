"""Review queue v2: filter cleaning, Frappe filters, sorting, paging, score drawer, not-in-CRM reasons (pure)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.leadqueue import explain  # noqa: E402
from reckon_sales_agent.leadqueue import filters as qf


class CleanTests(unittest.TestCase):
    def test_default_is_pending_and_unknown_keys_are_dropped(self):
        self.assertEqual(qf.clean({}), {"review_status": "Pending"})
        self.assertEqual(qf.clean({"company": "Other Ltd", "sql": "1=1; drop"}), {"review_status": "Pending"})
        self.assertEqual(qf.clean(None), {"review_status": "Pending"})

    def test_all_statuses_and_bad_status(self):
        self.assertNotIn("review_status", qf.clean({"review_status": ""}))
        self.assertNotIn("review_status", qf.clean({"review_status": "Nope"}))
        self.assertEqual(qf.clean({"review_status": "Approved"})["review_status"], "Approved")

    def test_text_is_trimmed_and_wildcards_removed(self):
        out = qf.clean({"city": "  Dha%ka_ ", "q": "x" * 500})
        self.assertEqual(out["city"], "Dhaka")
        self.assertEqual(len(out["q"]), 80)

    def test_numbers_clamped_and_swapped(self):
        out = qf.clean({"score_min": 90, "score_max": 20, "identity_min": 500, "score_x": 1})
        self.assertEqual((out["score_min"], out["score_max"], out["identity_min"]), (20, 90, 100))
        self.assertNotIn("score_min", qf.clean({"score_min": "abc"}))
        self.assertNotIn("score_min", qf.clean({"score_min": float("nan")}))
        self.assertEqual(qf.clean({"score_min": 0})["score_min"], 0)

    def test_choices_only(self):
        out = qf.clean({"has_email": "yes", "has_phone": "maybe", "email_status": "Free mailbox", "phone_status": "x",
                        "duplicate": "no", "qualification": "Qualified"})
        self.assertEqual(out["has_email"], "yes")
        self.assertNotIn("has_phone", out)
        self.assertNotIn("phone_status", out)
        self.assertEqual((out["email_status"], out["duplicate"], out["qualification"]), ("Free mailbox", "no", "Qualified"))

    def test_sort_and_page(self):
        self.assertEqual(qf.sort_key("name"), "name")
        self.assertEqual(qf.sort_key("creation; drop table"), "best")
        self.assertEqual([qf.page_number(v) for v in (0, "x", None, 3, 10**9)], [1, 1, 1, 3, qf.MAX_PAGE])
        for order in qf.SORTS.values():
            self.assertRegex(order, r"^[a-z_ ,]+$")


class FilterTests(unittest.TestCase):
    def test_company_is_first_and_merged_hidden(self):
        rows = qf.frappe_filters(qf.clean({}), "Acme Ltd")
        self.assertEqual(rows[0], ["company", "=", "Acme Ltd"])
        self.assertIn(["merged_into", "is", "not set"], rows)

    def test_every_filter(self):
        flt = qf.clean({"review_status": "", "qualification": "Not scored", "source_type": "extension", "city": "Dhaka",
                        "industry": "Garments", "q": "tex", "score_min": 40, "score_max": 80, "identity_min": 60,
                        "has_email": "yes", "has_phone": "no", "duplicate": "yes", "discovery_campaign": "DC-1",
                        "campaign": "C-1"})
        rows = qf.frappe_filters(flt, "A", ["P-1", "P-2"])
        for expected in (["qualification_status", "is", "not set"], ["source_type", "=", "extension"],
                         ["city", "like", "%Dhaka%"], ["industry", "like", "%Garments%"],
                         ["business_name", "like", "%tex%"], ["fit_score", ">=", 40], ["fit_score", "<=", 80],
                         ["identity_confidence", ">=", 60], ["email", "is", "set"], ["phone", "is", "not set"],
                         ["possible_duplicate_of", "is", "set"], ["discovery_campaign", "=", "DC-1"],
                         ["name", "in", ["P-1", "P-2"]]):
            self.assertIn(expected, rows)
        self.assertFalse([r for r in rows if r[0] == "review_status"])

    def test_empty_campaign_matches_nothing(self):
        rows = qf.frappe_filters({"campaign": "C-1"}, "A", [])
        self.assertEqual([r for r in rows if r[0] == "name"], [["name", "in", ["-"]]])

    def test_checks_filter(self):
        rows = [{"n": 1, "e": "Invalid", "p": "Mobile"}, {"n": 2, "e": "Free mailbox", "p": "Mobile"},
                {"n": 3, "e": "Free mailbox", "p": "Check number"}]
        flt = qf.clean({"email_status": "Free mailbox", "phone_status": "Mobile"})
        self.assertTrue(qf.needs_wide(flt))
        kept = qf.apply_checks(rows, flt, lambda r: r["e"], lambda r: r["p"])
        self.assertEqual([r["n"] for r in kept], [2])
        self.assertFalse(qf.needs_wide(qf.clean({"city": "x"})))

    def test_window(self):
        self.assertEqual(qf.window(0, 1), (0, 1))
        self.assertEqual(qf.window(120, 3), (100, 3))
        self.assertEqual(qf.window(120, 9), (100, 3))   # past the end falls back to the last page
        self.assertEqual(qf.window(50, 2), (0, 1))


class ExplainTests(unittest.TestCase):
    def test_drawer_uses_stored_texts(self):
        q = {"result": "Qualified", "fit_score": 71.26, "buying_signal_score": 40, "evidence_confidence": 55,
             "contactability": "Phone", "explanation": "Industry matches: garments. 2 need signal(s) on the website.",
             "unknowns": "Operational complexity unknown.\nNo evidence of a current need.", "industry_fit": 80,
             "ai_risks": "Small team\nNew company"}
        out = explain.drawer({"qualification_status": "Qualified"}, q)
        self.assertEqual(out["scores"]["fit"], 71.3)
        self.assertEqual(out["why"], ["Industry matches: garments.", "2 need signal(s) on the website."])
        self.assertEqual(out["unknowns"], ["Operational complexity unknown.", "No evidence of a current need."])
        self.assertEqual(out["parts"], [{"key": "industry_fit", "label": "Industry match", "value": 80.0}])
        self.assertTrue(out["has_score"])
        self.assertEqual(out["ai_risks"], ["Small team", "New company"])

    def test_override_wins_and_no_score(self):
        out = explain.drawer({}, {"result": "Not Qualified", "override_result": "Qualified", "override_reason": "Met them"})
        self.assertEqual((out["result"], out["overridden"], out["override_reason"]), ("Qualified", True, "Met them"))
        empty = explain.drawer({"fit_score": 12}, None)
        self.assertFalse(empty["has_score"])
        self.assertEqual((empty["why"], empty["unknowns"], empty["scores"]["fit"]), ([], [], 12.0))

    def test_not_in_crm_reasons(self):
        full = {"business_name": "A", "email": "a@a.com", "phone": "1"}
        self.assertEqual(explain.not_in_crm_reason({"merged_into": "P-2"}, full)["code"], "merged")
        r = explain.not_in_crm_reason({"email": "a@a.com"}, {})
        self.assertEqual((r["code"], r["action"]), ("name_restricted", "research"))
        r = explain.not_in_crm_reason({"email": "a@a.com", "phone": "1"}, {"business_name": "A", "phone": "1"})
        self.assertEqual(r["code"], "contact_restricted")
        r = explain.not_in_crm_reason({"email": "a@a.com", "phone": "1"}, full)
        self.assertEqual((r["code"], r["action"]), ("not_synced", "sync"))


if __name__ == "__main__":
    unittest.main()
