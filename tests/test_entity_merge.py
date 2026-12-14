"""Merge, undo, candidate search and the merge API over an in-memory fake Frappe: Company isolation included."""
import importlib
import itertools
import json
import sys
import types
import unittest
from unittest.mock import patch


class PermissionError_(Exception):
    pass


class Store:
    def __init__(self):
        self.t: dict[str, dict] = {}
        self.ids = itertools.count(1)
        self.user = "mgr@acme"
        self.denied: set[str] = set()
        self.activity: list = []

    def tab(self, dt):
        return self.t.setdefault(dt, {})


class Doc(types.SimpleNamespace):
    def __getattr__(self, k):          # a real Document returns None for an unset field
        if k.startswith("_"):
            raise AttributeError(k)
        return None

    def get(self, k, d=None):
        return getattr(self, k, d)

    def check_permission(self, ptype="read"):
        if self.name in self._s.denied:
            raise PermissionError_(self.name)

    def db_set(self, a, b=None, update_modified=True):
        for k, v in (a if isinstance(a, dict) else {a: b}).items():
            setattr(self, k, v)
            self._s.tab("Sales Prospect")[self.name][k] = v

    def insert(self, **kw):
        row = {k: v for k, v in vars(self).items() if k != "_s"}
        row["name"] = row.get("name") or f"{row['doctype'][:3]}-{next(self._s.ids)}"
        self._s.tab(row["doctype"])[row["name"]] = row
        return self


def make_frappe(s: Store):
    f = types.ModuleType("frappe")
    f.PermissionError = PermissionError_
    f.session = types.SimpleNamespace(user="mgr@acme")
    f.local = types.SimpleNamespace()
    f.utils = types.SimpleNamespace(now_datetime=lambda: "2026-12-14 10:00:00")
    f._ = lambda x: x

    def throw(msg, exc=None):
        raise (exc or ValueError)(msg)
    f.throw = throw

    def match(row, filters):
        for k, v in (filters or {}).items():
            cur = row.get(k)
            if isinstance(v, list):
                op, val = v
                if op == "!=" and cur == val:
                    return False
                if op == "like" and not (str(val).strip("%").replace("\\", "") in str(cur or "") if cur else False):
                    return False
                if op == "is" and val == "not set" and cur:
                    return False
            elif cur != v:
                return False
        return True

    def get_all(dt, filters=None, fields=None, pluck=None, order_by=None, limit=None):
        rows = [r for r in s.tab(dt).values() if match(r, filters)][: limit or 10**9]
        if pluck:
            return [r.get(pluck) if pluck != "name" else r["name"] for r in rows]
        return [{k: r.get(k) for k in (fields or r)} for r in rows]

    def get_doc(a, name=None):
        if isinstance(a, dict):
            return Doc(_s=s, **a)
        if name not in s.tab(a):
            raise KeyError(name)
        return Doc(_s=s, **s.tab(a)[name])

    def get_value(dt, flt, field="name"):
        rows = [r for r in s.tab(dt).values() if (match(r, flt) if isinstance(flt, dict) else r["name"] == flt)]
        return rows[0].get(field) if rows else None

    def set_value(dt, name, field, value=None, update_modified=True):
        for k, v in (field if isinstance(field, dict) else {field: value}).items():
            s.tab(dt)[name][k] = v

    f.get_all, f.get_doc = get_all, get_doc
    f.db = types.SimpleNamespace(get_value=get_value, set_value=set_value, table_exists=lambda dt: True,
                                 has_column=lambda dt, c: True)
    f.whitelist = lambda **kw: (lambda fn: fn)
    rl = types.ModuleType("frappe.rate_limiter")
    rl.rate_limit = lambda **kw: (lambda fn: fn)
    f.rate_limiter = rl
    return f, rl


class MergeBase(unittest.TestCase):
    def setUp(self):
        self.s = Store()
        frappe, rl = make_frappe(self.s)
        usage = types.ModuleType("reckon_sales_agent.usage")
        usage.log_activity = lambda company, action, ref=None, summary="", **kw: self.s.activity.append((company, action, getattr(ref, "name", None)))
        tenancy = types.ModuleType("reckon_sales_agent.crm_tenancy")
        tenancy.find_organization = lambda *a: None
        tenant = types.ModuleType("reckon_sales_agent.tenant")
        tenant.current_company = lambda: self.company
        frappe.get_roles = lambda: ["Reckon Sales Agent Manager"]
        frappe.DoesNotExistError = KeyError
        tenant.get_tenant_doc = lambda dt, name, ptype="read": self._tenant(dt, name, ptype)
        mods = {"frappe": frappe, "frappe.rate_limiter": rl, "reckon_sales_agent.usage": usage,
                "reckon_sales_agent.crm_tenancy": tenancy, "reckon_sales_agent.tenant": tenant}
        p = patch.dict(sys.modules, mods)
        p.start()
        self.addCleanup(p.stop)
        for m in ("crm_sync", "api_v1_leadmerge", "discovery.dedup"):
            sys.modules.pop("reckon_sales_agent." + m, None)
            self.addCleanup(sys.modules.pop, "reckon_sales_agent." + m, None)
        self.crm = importlib.import_module("reckon_sales_agent.crm_sync")
        self.dedup = importlib.import_module("reckon_sales_agent.discovery.dedup")
        self.api = importlib.import_module("reckon_sales_agent.api_v1_leadmerge")
        self.company = "acme"

    def _tenant(self, dt, name, ptype):
        doc = sys.modules["frappe"].get_doc(dt, name)
        doc.check_permission(ptype)
        if doc.company != self.company:
            raise PermissionError_("other company")
        return doc

    def prospect(self, name, company="acme", **kw):
        row = {"doctype": "Sales Prospect", "name": name, "company": company, "review_status": "Pending", **kw}
        self.s.tab("Sales Prospect")[name] = row
        return row

    def link(self, dt, name, prospect, **kw):
        self.s.tab(dt)[name] = {"doctype": dt, "name": name, "prospect": prospect, **kw}


class MergeTests(MergeBase):
    def setUp(self):
        super().setUp()
        self.prospect("S", business_name="Rahman Traders", city="Dhaka", tags="vip", sources_seen="maps", email="a@x.com")
        self.prospect("L", business_name="রহমান ট্রেডার্স", city="Dhaka", tags="eid", sources_seen="yp", phone="+8801711123456",
                      review_notes="call back", crm_lead="LEAD-9", provenance_json='{"phone": {"source": "yp"}}')
        self.s.tab("CRM Lead")["LEAD-9"] = {"name": "LEAD-9", "rsa_prospect": "L"}
        self.link("Sales Research Report", "SRR-1", "L")
        self.link("Conv Contact Note", "N-1", "L")
        self.link("Sales Research Report", "SRR-2", "S")

    def test_merge_moves_everything_and_logs(self):
        log = self.crm.merge_prospects(sys.modules["frappe"].get_doc("Sales Prospect", "L"), "S", "same shop")
        t = self.s.tab
        self.assertEqual((t("Sales Research Report")["SRR-1"]["prospect"], t("Conv Contact Note")["N-1"]["prospect"]), ("S", "S"))
        S, L = t("Sales Prospect")["S"], t("Sales Prospect")["L"]
        self.assertEqual((S["phone"], S["crm_lead"], S["tags"]), ("+8801711123456", "LEAD-9", "vip, eid"))
        self.assertEqual(S["sources_seen"], "maps\nyp")
        self.assertIn("call back", S["review_notes"])
        self.assertEqual((L["review_status"], L["merged_into"]), ("Merged", "S"))
        self.assertEqual(S["email"], "a@x.com")                              # never overwritten
        self.assertEqual(self.crm.last_merge("S")["duplicate"], "L")
        self.assertEqual(t("CRM Lead")["LEAD-9"]["rsa_prospect"], "S")
        self.assertEqual(log["moved"]["Sales Research Report"], ["SRR-1"])
        self.assertIn(("acme", "prospect_merged", "L"), self.s.activity)

    def test_undo_restores_rows_fields_and_loser(self):
        self.crm.merge_prospects(sys.modules["frappe"].get_doc("Sales Prospect", "L"), "S")
        self.s.tab("Sales Prospect")["S"]["tags"] = "vip, eid, hot"          # edited after the merge
        out = self.crm.undo_last_merge("S")
        t = self.s.tab
        self.assertEqual(out["kept_edits"], ["tags"])
        self.assertEqual(t("Sales Research Report")["SRR-1"]["prospect"], "L")
        self.assertEqual(t("Sales Research Report")["SRR-2"]["prospect"], "S")
        S, L = t("Sales Prospect")["S"], t("Sales Prospect")["L"]
        self.assertEqual((S["phone"] or "", S["tags"], S["crm_lead"]), ("", "vip, eid, hot", None))
        self.assertEqual((L["review_status"], L["merged_into"], L["possible_duplicate_of"]), ("Pending", None, "S"))
        self.assertIsNone(self.crm.last_merge("S"))
        self.assertEqual(t("CRM Lead")["LEAD-9"]["rsa_prospect"], "L")
        with self.assertRaises(ValueError):
            self.crm.undo_last_merge("S")                                     # nothing left to undo

    def test_cannot_merge_across_companies_or_twice_or_into_self(self):
        self.prospect("X", company="beta", business_name="Rahman Traders", city="Dhaka")
        frappe = sys.modules["frappe"]
        with self.assertRaises(PermissionError_):
            self.crm.merge_prospects(frappe.get_doc("Sales Prospect", "L"), "X")
        with self.assertRaises(ValueError):
            self.crm.merge_prospects(frappe.get_doc("Sales Prospect", "L"), "L")
        self.crm.merge_prospects(frappe.get_doc("Sales Prospect", "L"), "S")
        with self.assertRaises(ValueError):
            self.crm.merge_prospects(frappe.get_doc("Sales Prospect", "L"), "S")
        self.assertEqual(self.s.tab("Sales Research Report")["SRR-1"]["prospect"], "S")

    def test_permission_is_checked_on_both_sides(self):
        self.s.denied.add("S")
        with self.assertRaises(PermissionError_):
            self.crm.merge_prospects(sys.modules["frappe"].get_doc("Sales Prospect", "L"), "S")
        self.assertEqual(self.s.tab("Sales Prospect")["L"]["review_status"], "Pending")

    def test_campaign_member_not_duplicated_in_same_campaign(self):
        self.link("Sales Campaign Member", "M-1", "S", campaign="C1")
        self.link("Sales Campaign Member", "M-2", "L", campaign="C1")
        self.link("Sales Campaign Member", "M-3", "L", campaign="C2")
        self.crm.merge_prospects(sys.modules["frappe"].get_doc("Sales Prospect", "L"), "S")
        got = {k: v["prospect"] for k, v in self.s.tab("Sales Campaign Member").items()}
        self.assertEqual(got, {"M-1": "S", "M-2": "L", "M-3": "S"})

    def test_review_action_merge_goes_through_the_service(self):
        self.crm.review(sys.modules["frappe"].get_doc("Sales Prospect", "L"), "merge", "dup", "S")
        self.assertEqual(self.s.tab("Sales Prospect")["L"]["merged_into"], "S")
        with self.assertRaises(ValueError):
            self.crm.review(sys.modules["frappe"].get_doc("Sales Prospect", "S"), "merge", None, None)

    def dump(self):
        return json.dumps({k: v for k, v in self.s.t.items() if v}, sort_keys=True, default=str)

    def test_preview_changes_nothing(self):
        before = self.dump()
        out = self.crm.merge_preview("L", "S")
        self.assertEqual(self.dump(), before)
        self.assertEqual(out["records_moved"], {"Sales Research Report": 1, "Conv Contact Note": 1})
        self.assertIn("phone", out["fields_changed"])
        self.assertTrue(out["match"]["reasons"])


class CandidateTests(MergeBase):
    def test_finds_bangla_match_flags_and_isolates_company(self):
        self.prospect("A", business_name="রহমান ট্রেডার্স লিমিটেড", city="Dhaka", normalized_name="রহমান ট্রেডার্স")
        self.prospect("B", company="beta", business_name="Rahman Traders", city="Dhaka", normalized_name="rahman traders")
        self.prospect("M", business_name="Rahman Traders", city="Dhaka", normalized_name="rahman traders", review_status="Merged")
        fields = {"business_name": "Rahman Traders Ltd", "city": "Dhaka"}
        got = self.dedup.find_candidates("acme", fields)
        self.assertEqual([c.name for c in got], ["A"])
        self.assertTrue(got[0].reasons)
        self.assertEqual(self.dedup.find_possible_duplicate("acme", fields), "A")
        self.assertEqual([c.name for c in self.dedup.find_candidates("beta", fields)], ["B"])
        self.assertIsNone(self.dedup.find_possible_duplicate("acme", {"business_name": "Moon Pharmacy", "city": "Dhaka"}))

    def test_api_candidates_and_merge_and_undo(self):
        self.prospect("A", business_name="Karim Enterprise", city="Dhaka", normalized_name="karim")
        self.prospect("B", business_name="করিম এন্টারপ্রাইজ", city="Dhaka", normalized_name="করিম")
        got = self.api.list_duplicate_candidates("A")
        self.assertEqual(got[0]["name"], "B")
        out = self.api.merge_prospect("B", "A")
        self.assertEqual((out["survivor"], out["duplicate"]), ("A", "B"))
        self.assertEqual(self.api.get_last_merge("A")["duplicate"], "B")
        self.assertEqual(self.api.undo_merge("A")["duplicate"], "B")
        with self.assertRaises(PermissionError_):
            self.prospect("Z", company="beta", business_name="Z")
            self.api.merge_prospect("B", "Z")
        with self.assertRaises(ValueError):
            self.api.merge_prospect("", "A")


class DataQualityTests(unittest.TestCase):
    def test_fuzzy_pass_marks_later_row_only(self):
        from reckon_sales_agent.agents.data_quality import plan_fixes

        rows = [{"name": "A", "business_name": "Karim Enterprise", "city": "Dhaka"},
                {"name": "B", "business_name": "করিম এন্টারপ্রাইজ", "city": "Dhaka"},
                {"name": "C", "business_name": "Merged One", "city": "Dhaka", "review_status": "Merged"}]
        dups = plan_fixes(rows)["duplicates"]
        self.assertEqual([(d[0], d[1]) for d in dups], [("B", "A")])
        self.assertIn("likely same business", dups[0][2])
        rows[1]["possible_duplicate_of"] = "A"
        self.assertEqual(plan_fixes(rows)["duplicates"], [])


if __name__ == "__main__":
    unittest.main()
