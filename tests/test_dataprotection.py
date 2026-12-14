"""DP1 data protection: policy, classification, outreach gate, erasure plan, retention (pure) and the service over a
small in-memory fake of Frappe (Company isolation, hash-only suppression, API permissions)."""
import importlib
import json
import sys
import types
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from reckon_sales_agent.dataprotection import erasure, gate  # noqa: E402
from reckon_sales_agent.dataprotection.classify import classify, country_of  # noqa: E402
from reckon_sales_agent.dataprotection.policy import Policy, policy_from_dict, render_notice  # noqa: E402

A, B = "Acme Ltd", "Other Ltd"


class PolicyTests(unittest.TestCase):
    def test_defaults_are_bangladesh_legitimate_interest(self):
        p = Policy()
        self.assertEqual(p.countries, ["Bangladesh"])
        self.assertEqual(p.basis_for("bangladesh"), "legitimate_interest")
        self.assertTrue(p.in_scope(" bangladesh "))
        self.assertFalse(p.in_scope("India"))

    def test_bad_values_fall_back_to_defaults(self):
        p = policy_from_dict({"default_basis": "nonsense", "sole_trader_route": "x", "countries": [],
                              "retention_days": {"Pending": "abc", "Rejected": 99999, "Bogus": 5, "Approved": 10}})
        self.assertEqual(p.default_basis, "legitimate_interest")
        self.assertEqual(p.sole_trader_route, "review")
        self.assertEqual(p.countries, ["Bangladesh"])
        self.assertEqual(p.retention_days["Pending"], 180)
        self.assertEqual(p.retention_days["Rejected"], 30)
        self.assertEqual(p.retention_days["Approved"], 10)
        self.assertNotIn("Bogus", p.retention_days)

    def test_round_trip(self):
        p = policy_from_dict({"countries": ["Bangladesh", "India"], "block_out_of_scope": True, "sole_trader_route": "block"})
        self.assertEqual(policy_from_dict(json.loads(json.dumps(p.to_dict()))), p)

    def test_notice_has_both_languages_and_fills_placeholders(self):
        p = Policy()
        self.assertIn("STOP", render_notice(p, "en", "our service", "this link"))
        self.assertIn("this link", render_notice(p, "bn", "x", "this link"))
        self.assertNotIn("{offer}", render_notice(p, "bn", "x", "y"))


class ClassifyTests(unittest.TestCase):
    def setUp(self):
        self.p = Policy()

    def test_company_with_own_domain_is_business(self):
        c = classify({"business_name": "Rahim Bakery", "email": "info@rahimbakery.com", "website": "https://www.rahimbakery.com",
                      "phone": "+8801812345678"}, self.p)
        self.assertEqual((c.contact_type, c.country, c.needs_review), ("business", "Bangladesh", False))

    def test_personal_mail_means_sole_trader_and_review(self):
        c = classify({"business_name": "Karim Stores", "email": "karim@gmail.com", "phone": "+8801700000000"}, self.p)
        self.assertEqual(c.contact_type, "sole_trader")
        self.assertTrue(c.needs_review)

    def test_gmail_on_own_site_domain_is_not_flagged_when_site_is_gmail_like(self):
        c = classify({"business_name": "X Ltd", "email": "x@gmail.com", "website": "https://x.example"}, self.p)
        self.assertEqual(c.contact_type, "sole_trader")

    def test_name_equals_contact_name(self):
        c = classify({"business_name": "Md Alam", "contact_name": "md alam", "website": "https://alam.example"}, self.p)
        self.assertEqual(c.contact_type, "sole_trader")

    def test_country_from_phone_then_address(self):
        self.assertEqual(country_of({"phone": "+91 98765 43210"}), "India")
        self.assertEqual(country_of({"address": "Road 9, Dhaka, Bangladesh"}), "Bangladesh")
        self.assertEqual(country_of({"country": "Nepal", "phone": "+880171"}), "Nepal")
        self.assertEqual(country_of({"phone": "01712345678"}), "")

    def test_out_of_scope_and_unknown_country_need_review(self):
        self.assertFalse(classify({"business_name": "A", "website": "https://a.example", "country": "India"}, self.p).in_scope)
        c = classify({"business_name": "A", "website": "https://a.example"}, self.p)
        self.assertTrue(c.needs_review)
        self.assertIn("The country could not be worked out.", c.reasons)

    def test_allow_route_means_sole_trader_alone_needs_no_review(self):
        p = policy_from_dict({"sole_trader_route": "allow"})
        c = classify({"business_name": "K", "email": "k@gmail.com", "country": "Bangladesh"}, p)
        self.assertEqual(c.contact_type, "sole_trader")
        self.assertFalse(c.needs_review)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.p = Policy()
        self.biz = classify({"business_name": "R", "email": "i@r.example", "website": "https://r.example",
                             "country": "Bangladesh"}, self.p)

    def test_clean_business_with_notice_is_allowed(self):
        d = gate.decide(self.p, self.biz, notice_ready=True)
        self.assertEqual((d.action, d.allowed), ("allow", True))

    def test_missing_notice_warns(self):
        d = gate.decide(self.p, self.biz)
        self.assertEqual(d.action, "warn")
        self.assertTrue(d.allowed)

    def test_do_not_contact_and_suppressed_block(self):
        self.assertEqual(gate.decide(self.p, self.biz, do_not_contact=True, notice_ready=True).action, "block")
        self.assertEqual(gate.decide(self.p, self.biz, suppressed=True, notice_ready=True).action, "block")

    def test_sole_trader_routes(self):
        c = classify({"business_name": "K", "email": "k@gmail.com", "country": "Bangladesh"}, self.p)
        self.assertEqual(gate.decide(self.p, c, notice_ready=True).action, "warn")
        block = policy_from_dict({"sole_trader_route": "block"})
        self.assertEqual(gate.decide(block, c, notice_ready=True).action, "block")
        allow = policy_from_dict({"sole_trader_route": "allow"})
        self.assertEqual(gate.decide(allow, c, notice_ready=True).action, "allow")

    def test_out_of_scope_warns_or_blocks_by_policy(self):
        c = classify({"business_name": "A", "website": "https://a.example", "country": "India"}, self.p)
        self.assertEqual(gate.decide(self.p, c, notice_ready=True).action, "warn")
        strict = policy_from_dict({"block_out_of_scope": True})
        self.assertEqual(gate.decide(strict, c, notice_ready=True).action, "block")

    def test_notice_not_required_when_policy_off(self):
        off = policy_from_dict({"require_notice": False})
        self.assertEqual(gate.decide(off, self.biz).action, "allow")


class ErasureTests(unittest.TestCase):
    ROW = {"business_name": "Karim Stores", "contact_name": "Karim", "email": "Karim@Gmail.com", "phone": "+8801700000000",
           "website": "https://karim.example", "domain": "karim.example", "social_profiles": "fb.com/karim"}

    def test_contact_erasure_keeps_business_name(self):
        updates, sup = erasure.plan_erasure(self.ROW)
        self.assertEqual(updates["email"], "")
        self.assertEqual(updates["phone"], "")
        self.assertEqual(updates["contact_name"], "")
        self.assertNotIn("business_name", updates)
        self.assertEqual({t for t, _ in sup}, {"Email", "Phone"})
        self.assertEqual(updates["do_not_contact"], 1)
        self.assertEqual(updates["provenance_json"], "{}")

    def test_full_erasure_removes_identity_and_suppresses_domain(self):
        updates, sup = erasure.plan_erasure(self.ROW, full=True)
        self.assertEqual(updates["business_name"], erasure.ERASED_NAME)
        self.assertEqual(updates["website"], "")
        self.assertIn(("Domain", "karim.example"), sup)

    def test_retention_due_by_status(self):
        pol = Policy()
        rows = [
            {"name": "P1", "review_status": "Rejected", "modified": datetime(2026, 10, 1)},   # 74 days > 30
            {"name": "P2", "review_status": "Pending", "modified": datetime(2026, 10, 1)},    # 74 days < 180
            {"name": "P3", "review_status": "Rejected", "modified": date(2026, 12, 10)},      # fresh
            {"name": "P4", "review_status": "Rejected", "modified": datetime(2026, 1, 1), "business_name": erasure.ERASED_NAME},
        ]
        self.assertEqual(erasure.due_for_retention(rows, pol, date(2026, 12, 14)), ["P1"])


# --- service over a fake Frappe ---------------------------------------------------------------------------------
class Doc(dict):
    __getattr__ = dict.get

    def as_dict(self):
        return dict(self)

    def add_comment(self, kind, text):
        self["_comments"] = self.get("_comments", []) + [text]
        FAKE["comments"].append((self["name"], text))


FAKE: dict = {}


def _make_frappe():
    f = types.ModuleType("frappe")
    f.DoesNotExistError = type("DoesNotExistError", (Exception,), {})
    f.PermissionError = type("PermissionError", (Exception,), {})
    f.session = types.SimpleNamespace(user="m@acme.example")

    def throw(msg, exc=Exception):
        raise exc(msg)

    f.throw = throw
    f.whitelist = lambda **kw: (lambda fn: fn)
    f.get_roles = lambda: FAKE["roles"]
    f._ = lambda s: s
    f.log_error = lambda **kw: None

    def get_doc(dt, name):
        return Doc(FAKE["prospects"][name])

    def exists(dt, name):
        return name in FAKE["settings"] if dt == "Sales Agent Settings" else False

    def get_value(dt, flt, field="name"):
        if dt == "Sales Agent Settings":
            return FAKE["settings"].get(flt, {}).get(field)
        for r in FAKE["supp"]:
            if r["company"] == flt["company"] and r["value_hash"] == flt["value_hash"]:
                return r["name"]
        return None

    def set_value(dt, name, field, value=None, update_modified=True):
        if dt == "Sales Agent Settings":
            FAKE["settings"][name][field] = value
        elif dt == "Sales Prospect":
            FAKE["prospects"][name].update(field)
        else:
            for r in FAKE["supp"]:
                if r["name"] == name:
                    r[field] = value

    def get_all(dt, filters=None, fields=None, order_by=None, limit=None, pluck=None):
        if dt == "Sales Suppression Entry":
            out = [r for r in FAKE["supp"] if r["company"] == filters["company"] and str(r["source"]).startswith("erasure:")]
            return [types.SimpleNamespace(entry_type=r["entry_type"], display_value=r["display_value"], source=r["source"],
                                          creation="2026-12-14") for r in out]
        if dt == "Sales Prospect":
            return [{**p, "name": n} for n, p in FAKE["prospects"].items() if p["company"] == filters["company"]
                    and not p.get("crm_lead")]
        return []

    f.db = types.SimpleNamespace(exists=exists, get_value=get_value, set_value=set_value, commit=lambda: None)
    f.get_doc, f.get_all = get_doc, get_all
    utils = types.ModuleType("frappe.utils")
    utils.add_days = lambda d, n: d
    utils.today = lambda: "2026-12-14"
    f.utils = utils
    rl = types.ModuleType("frappe.rate_limiter")
    rl.rate_limit = lambda **kw: (lambda fn: fn)
    f.rate_limiter = rl
    return f, utils, rl


class ServiceTests(unittest.TestCase):
    def setUp(self):
        FAKE.clear()
        FAKE.update({"roles": ["Reckon Sales Agent Manager"], "comments": [], "supp": [],
                     "settings": {A: {"data_protection_json": ""}, B: {"data_protection_json": ""}},
                     "prospects": {
                         "P-1": {"name": "P-1", "company": A, "business_name": "Karim Stores", "email": "k@gmail.com",
                                 "phone": "+8801700000000", "website": "", "country": "Bangladesh", "do_not_contact": 0,
                                 "review_status": "Pending"},
                         "P-2": {"name": "P-2", "company": B, "business_name": "Other", "email": "o@other.example",
                                 "phone": "+8801800000000", "country": "Bangladesh", "review_status": "Pending"}}})
        f, utils, rl = _make_frappe()
        supp = types.ModuleType("reckon_sales_agent.campaigns.suppression")
        from reckon_sales_agent.discovery.normalize import (
            mask,
            normalize_domain,
            normalize_email,
            normalize_phone,
            value_hash,
        )

        def suppress(company, entry_type, value, reason, source):
            digest = value_hash(entry_type, value)
            if not any(r["company"] == company and r["value_hash"] == digest for r in FAKE["supp"]):
                normal = {"Email": normalize_email, "Phone": normalize_phone, "Domain": normalize_domain}[entry_type](value)
                FAKE["supp"].append({"name": f"S{len(FAKE['supp'])}", "company": company, "entry_type": entry_type,
                                     "value": normal, "value_hash": digest, "display_value": mask(normal), "source": source})

        def is_suppressed(company, email=None, phone=None, website=None, channel="Email"):
            hs = [value_hash("Email", email)] if email else []
            hs += [value_hash("Phone", phone)] if phone else []
            return any(r["company"] == company and r["value_hash"] in hs for r in FAKE["supp"])

        supp.suppress, supp.is_suppressed = suppress, is_suppressed
        usage = types.ModuleType("reckon_sales_agent.usage")
        usage.get_settings = lambda company: None
        tenant = types.ModuleType("reckon_sales_agent.tenant")
        tenant.current_company = lambda: A
        mods = {"frappe": f, "frappe.utils": utils, "frappe.rate_limiter": rl,
                "reckon_sales_agent.campaigns.suppression": supp, "reckon_sales_agent.usage": usage,
                "reckon_sales_agent.tenant": tenant}
        p = patch.dict(sys.modules, mods)
        p.start()
        self.addCleanup(p.stop)
        for m in ("reckon_sales_agent.dataprotection.service", "reckon_sales_agent.api_v1_dataprotection"):
            sys.modules.pop(m, None)
            self.addCleanup(sys.modules.pop, m, None)
        self.svc = importlib.import_module("reckon_sales_agent.dataprotection.service")
        self.api = importlib.import_module("reckon_sales_agent.api_v1_dataprotection")

    def test_policy_saved_per_company_and_validated(self):
        self.svc.save_policy(A, {"countries": ["Bangladesh", "India"], "default_basis": "bogus"})
        self.assertEqual(self.svc.load_policy(A).countries, ["Bangladesh", "India"])
        self.assertEqual(self.svc.load_policy(A).default_basis, "legitimate_interest")
        self.assertEqual(self.svc.load_policy(B).countries, ["Bangladesh"])

    def test_erasure_clears_fields_keeps_only_hashes_and_logs(self):
        r = self.svc.erase_prospect(A, "P-1", reason="asked by email")
        row = FAKE["prospects"]["P-1"]
        self.assertEqual((row["email"], row["phone"], row["do_not_contact"]), ("", "", 1))
        self.assertEqual(sorted(r["kept_hashes"]), ["Email", "Phone"])
        for entry in FAKE["supp"]:
            self.assertEqual(entry["value"], "")  # no raw value kept
            self.assertTrue(entry["value_hash"])
        self.assertNotIn("k@gmail.com", json.dumps(FAKE["supp"]))
        self.assertTrue(FAKE["comments"])
        log = self.svc.erasure_log(A)
        self.assertEqual(len(log), 2)
        self.assertEqual(log[0]["reason"], "asked by email")

    def test_erased_person_stays_suppressed(self):
        self.svc.erase_prospect(A, "P-1")
        from reckon_sales_agent.campaigns.suppression import is_suppressed

        self.assertTrue(is_suppressed(A, email="K@Gmail.com"))
        self.assertFalse(is_suppressed(B, email="k@gmail.com"))  # other Company unaffected

    def test_other_company_prospect_is_refused(self):
        with self.assertRaises(sys.modules["frappe"].DoesNotExistError):
            self.svc.erase_prospect(A, "P-2")
        with self.assertRaises(sys.modules["frappe"].DoesNotExistError):
            self.svc.classify_prospect(A, "P-2")
        self.assertEqual(FAKE["prospects"]["P-2"]["email"], "o@other.example")

    def test_check_outreach_warns_for_sole_trader_and_blocks_after_erasure_flag(self):
        r = self.svc.check_outreach(A, "P-1", notice_ready=True)
        self.assertEqual(r["action"], "warn")
        FAKE["prospects"]["P-1"]["do_not_contact"] = 1
        self.assertEqual(self.svc.check_outreach(A, "P-1", notice_ready=True)["action"], "block")

    def test_retention_sweep_erases_only_due_rows(self):
        FAKE["prospects"]["P-1"].update({"review_status": "Rejected", "modified": datetime(2026, 1, 1)})
        self.svc.frappe.get_all = lambda dt, filters=None, fields=None, **kw: (
            [{"name": "P-1", "business_name": "Karim Stores", "review_status": "Rejected", "modified": datetime(2026, 1, 1)},
             {"name": "P-9", "business_name": "Fresh", "review_status": "Rejected", "modified": datetime(2026, 12, 13)}]
            if dt == "Sales Prospect" else [])
        FAKE["prospects"]["P-9"] = {"name": "P-9", "company": A, "business_name": "Fresh", "email": "f@f.example"}
        self.assertEqual(self.svc.retention_sweep(A, date(2026, 12, 14)), 1)
        self.assertEqual(FAKE["prospects"]["P-1"]["email"], "")
        self.assertEqual(FAKE["prospects"]["P-9"]["email"], "f@f.example")

    def test_api_permissions(self):
        FAKE["roles"] = ["Reckon Sales Agent User"]
        self.assertIn("policy", self.api.get_policy())
        self.assertFalse(self.api.get_policy()["can_edit"])
        with self.assertRaises(sys.modules["frappe"].PermissionError):
            self.api.save_policy({"countries": ["India"]})
        with self.assertRaises(sys.modules["frappe"].PermissionError):
            self.api.erase_prospect("P-1", confirm="P-1")
        FAKE["roles"] = ["Guest"]
        with self.assertRaises(sys.modules["frappe"].PermissionError):
            self.api.get_policy()

    def test_api_erase_needs_the_id_typed_again(self):
        with self.assertRaisesRegex(Exception, "Type the prospect ID"):
            self.api.erase_prospect("P-1", confirm="P-2")
        self.assertEqual(FAKE["prospects"]["P-1"]["email"], "k@gmail.com")
        self.assertEqual(self.api.erase_prospect("P-1", reason="asked", confirm="P-1")["prospect"], "P-1")


if __name__ == "__main__":
    unittest.main()
