"""LA-DP: erasing one person's data (pure helpers and the service over a small in-memory fake)."""
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from reckon_sales_agent.dataprotection import person  # noqa: E402

A, B = "Acme Ltd", "Other Ltd"


class PersonPureTests(unittest.TestCase):
    def test_identifiers_normalised_and_required(self):
        ids = person.identifiers(email=" K@Gmail.com ", phone="01700000000")
        self.assertEqual(ids["email"], "k@gmail.com")
        self.assertTrue(ids["phone"])
        with self.assertRaises(ValueError):
            person.identifiers(email="not-an-email", phone="")

    def test_confirm_word(self):
        self.assertTrue(person.confirmed(" erase "))
        self.assertFalse(person.confirmed(""))
        self.assertFalse(person.confirmed("yes"))

    def test_reason_is_a_fixed_code(self):
        self.assertEqual(person.clean_reason("Rahim Uddin asked"), "requested")
        self.assertEqual(person.clean_reason("other"), "other")

    def test_summary_counts_only(self):
        s = person.summarise(["a", "a"], ["m"], [], ["a"])
        self.assertEqual(s, {"prospects": 1, "campaign_members": 1, "research_notes": 0, "in_crm": 1, "found": True})
        self.assertFalse(person.summarise([], [], [], [])["found"])

    def test_member_updates_remove_contact_values(self):
        for f in ("email", "phone", "unsubscribe_token"):
            self.assertEqual(person.MEMBER_UPDATES[f], "")
        self.assertEqual(person.MEMBER_UPDATES["status"], "Stopped")


class PersonServiceTests(unittest.TestCase):
    def setUp(self):
        self.erased = []
        self.members = {"M-1": {"company": A, "prospect": "P-1", "email": "k@gmail.com", "phone": ""},
                        "M-2": {"company": A, "prospect": "", "email": "k@gmail.com", "phone": ""},
                        "M-3": {"company": B, "prospect": "", "email": "k@gmail.com", "phone": ""}}
        self.reports = {"R-1": types.SimpleNamespace(company=A, prospect="P-1", data={"summary": "x"})}
        self.prospects = {"P-1": {"company": A, "email": "k@gmail.com", "normalized_phone": ""},
                          "P-2": {"company": B, "email": "k@gmail.com", "normalized_phone": ""}}
        f = types.ModuleType("frappe")
        f.whitelist = lambda **kw: (lambda fn: fn)
        f._ = lambda s: s
        f.DoesNotExistError = type("DNE", (Exception,), {})
        utils = types.ModuleType("frappe.utils")
        utils.add_days = lambda d, n: d
        utils.today = lambda: "2026-12-16"
        f.utils = utils
        self.sets = []
        test = self

        def get_all(dt, filters=None, pluck=None, **kw):
            filters = filters or {}
            if dt == "Sales Prospect":
                rows = {n: p for n, p in test.prospects.items() if p["company"] == filters["company"]}
                if "email" in filters:
                    rows = {n: p for n, p in rows.items() if p["email"] == filters["email"]}
                if "normalized_phone" in filters:
                    rows = {n: p for n, p in rows.items() if p["normalized_phone"] == filters["normalized_phone"]}
                if "crm_lead" in filters:
                    rows = {}
                return list(rows)
            if dt == "Sales Campaign Member":
                out = []
                for n, m in test.members.items():
                    if m["company"] != filters["company"]:
                        continue
                    if "prospect" in filters and m["prospect"] not in filters["prospect"][1]:
                        continue
                    if "email" in filters and m["email"] != filters["email"]:
                        continue
                    out.append(n)
                return out
            if dt == "Sales Research Report":
                return [n for n, r in test.reports.items() if r.company == filters["company"]
                        and r.prospect in filters["prospect"][1]]
            return []

        def set_value(dt, name, vals, *a, **kw):
            test.sets.append((dt, name))
            if dt == "Sales Campaign Member":
                test.members[name].update(vals)

        f.get_all = get_all
        f.db = types.SimpleNamespace(
            get_value=lambda dt, name, field=None: test.prospects.get(name, {}).get("company"), set_value=set_value)
        f.logger = lambda *a: types.SimpleNamespace(info=lambda *x: None)
        f.session = types.SimpleNamespace(user="m@x.com")

        class Report:
            def __init__(s, r):
                s.r = r

            def set(s, k, v):
                s.r.data[k] = v

            def save(s, **kw):
                s.r.data["saved"] = True

        f.get_doc = lambda dt, name: Report(test.reports[name])
        mods = {"frappe": f, "frappe.utils": utils,
                "reckon_sales_agent.campaigns.suppression": types.ModuleType("x")}
        p = patch.dict(sys.modules, mods)
        p.start()
        self.addCleanup(p.stop)
        sys.modules.pop("reckon_sales_agent.dataprotection.service", None)
        self.addCleanup(sys.modules.pop, "reckon_sales_agent.dataprotection.service", None)
        self.svc = importlib.import_module("reckon_sales_agent.dataprotection.service")
        self.svc.erase_prospect = lambda company, name, **kw: self.erased.append((company, name))
        self.kept = []
        self.svc._keep_hash_only = lambda company, t, v, r: self.kept.append((company, t))

    def test_preview_is_counts_only_and_company_scoped(self):
        r = self.svc.preview_person_erasure(A, email="K@gmail.com")
        self.assertEqual((r["prospects"], r["campaign_members"], r["research_notes"]), (1, 2, 1))
        self.assertEqual(self.svc.preview_person_erasure(B, email="k@gmail.com")["prospects"], 1)
        self.assertEqual(self.svc.preview_person_erasure(A, prospect="P-2")["prospects"], 0)
        self.assertEqual(self.erased, [])

    def test_erase_clears_members_notes_and_keeps_hash_for_typed_email(self):
        r = self.svc.erase_person(A, email="k@gmail.com")
        self.assertEqual(self.erased, [(A, "P-1")])
        self.assertEqual(self.kept, [(A, "Email")])
        self.assertEqual(self.members["M-1"]["email"], "")
        self.assertEqual(self.members["M-2"]["status"], "Stopped")
        self.assertEqual(self.members["M-3"]["email"], "k@gmail.com")  # other Company untouched
        self.assertEqual(self.reports["R-1"].data["summary"], "")
        self.assertEqual(r["campaign_members"], 2)

    def test_rerun_is_safe(self):
        self.svc.erase_person(A, email="k@gmail.com")
        self.prospects["P-1"]["email"] = ""
        self.members["M-1"]["prospect"] = "P-1"
        again = self.svc.erase_person(A, email="k@gmail.com")
        self.assertEqual(again["prospects"], 0)

    def test_no_identifier_is_refused(self):
        with self.assertRaises(ValueError):
            self.svc.erase_person(A)


if __name__ == "__main__":
    unittest.main()
