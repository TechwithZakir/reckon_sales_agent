"""EN2: wiring enrichment into research (pure parts), provenance carry-over and the origins API."""
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.enrichment import service  # noqa: E402
from reckon_sales_agent.enrichment.contract import FieldValue, utcnow  # noqa: E402
from reckon_sales_agent.enrichment.explain import explain_provenance, level  # noqa: E402
from reckon_sales_agent.enrichment.merge import merge_all  # noqa: E402
from reckon_sales_agent.enrichment.wire import observations_from_pages  # noqa: E402

NOW = utcnow()


class Page:
    def __init__(self, url, phones=(), emails=(), social=()):
        self.url, self.phones, self.emails, self.social_profiles = url, list(phones), list(emails), list(social)


class WireTests(unittest.TestCase):
    def test_pages_become_observations_without_duplicates(self):
        pages = [Page("https://a.example/", ["+8801711000000"], ["info@a.example"], ["https://facebook.com/a"]),
                 Page("https://a.example/contact", ["+8801711000000"], ["info@a.example"])]
        obs = observations_from_pages(pages, best_email="info@a.example", now=NOW)
        fields = sorted(o.field for o in obs)
        self.assertEqual(fields, ["email", "phone", "social_links"])
        self.assertTrue(all(o.source_type == "onsite_text" for o in obs))

    def test_no_pages_no_observations(self):
        self.assertEqual(observations_from_pages([]), [])
        self.assertEqual(observations_from_pages(None), [])

    def test_per_field_cap(self):
        page = Page("https://a.example/", phones=[f"+88017110000{i:02d}" for i in range(20)])
        self.assertLessEqual(len(observations_from_pages([page])), 5)


class CarryOverTests(unittest.TestCase):
    def test_restricted_listing_value_stays_restricted_unless_site_confirms(self):
        old = {"phone": {"value": "+8801711000000", "source": "places_api", "retention_days": 30, "confidence": 0.9}}
        res = merge_all([FieldValue("phone", "+8801711000000", "directory", "", NOW, "x", 0.9)], NOW)
        _, prov = service.plan_updates({"phone": "+8801711000000"}, old, res)
        self.assertEqual(prov["phone"]["retention_days"], 30)

    def test_site_confirmed_value_is_not_restricted(self):
        old = {"phone": {"value": "+8801711000000", "source": "places_api", "retention_days": 30, "confidence": 0.6}}
        res = merge_all([FieldValue("phone", "+8801711000000", "onsite_jsonld", "https://a.example", NOW, "x")], NOW)
        _, prov = service.plan_updates({"phone": "+8801711000000"}, old, res)
        self.assertNotIn("retention_days", prov["phone"])

    def test_low_confidence_cannot_overwrite_high_confidence(self):
        old = {"email": {"value": "a@a.example", "source": "manual", "confidence": 0.95}}
        res = merge_all([FieldValue("email", "b@b.example", "search_snippet", "", NOW, "x")], NOW)
        updates, prov = service.plan_updates({"email": "a@a.example"}, old, res)
        self.assertEqual(updates, {})
        self.assertEqual(prov["email"]["value"], "a@a.example")


class ExplainTests(unittest.TestCase):
    def test_levels(self):
        self.assertEqual((level(0.9), level(0.6), level(0.2), level(None)), ("high", "medium", "low", "unknown"))

    def test_rows_are_plain_and_ordered(self):
        rows = explain_provenance({"email": {"value": "a@a.example", "source": "onsite_text", "confidence": 0.6,
                                             "conflict": True, "runner_up": "b@b.example"},
                                   "website": {"source": "company_website"}, "junk": "x"})
        self.assertEqual([r["field"] for r in rows], ["website", "email"])
        self.assertEqual(rows[1]["source"], "text on the business's own website")
        self.assertEqual((rows[1]["percent"], rows[1]["other_value"]), (60, "b@b.example"))
        self.assertEqual(rows[0]["confidence"], "unknown")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.roles = ["Reckon Sales Agent User"]
        f = types.ModuleType("frappe")
        f.PermissionError = type("PermissionError", (Exception,), {})
        f.DoesNotExistError = type("DoesNotExistError", (Exception,), {})
        f.session = types.SimpleNamespace(user="u@x.example")
        f.get_roles = lambda: self.roles
        f._ = lambda s: s
        f.whitelist = lambda **kw: (lambda fn: fn)

        def throw(msg, exc=Exception):
            raise exc(msg)

        f.throw = throw
        rows = {"P1": types.SimpleNamespace(company="Acme", provenance_json='{"email": {"value": "a@a.x", "source": "manual", "confidence": 0.9}}'),
                "P2": types.SimpleNamespace(company="Other", provenance_json="{}")}
        f.get_meta = lambda dt: types.SimpleNamespace(has_field=lambda fn: fn == "email")
        f.db = types.SimpleNamespace(get_value=lambda dt, name, fields, as_dict=False: (
            {"email": "now@a.x"} if isinstance(fields, list) and "email" in fields else rows.get(name)))
        tenant = types.ModuleType("reckon_sales_agent.tenant")
        tenant.current_company = lambda: "Acme"
        p = mock.patch.dict(sys.modules, {"frappe": f, "reckon_sales_agent.tenant": tenant})
        p.start()
        self.addCleanup(p.stop)
        sys.modules.pop("reckon_sales_agent.api_v1_provenance", None)
        self.addCleanup(sys.modules.pop, "reckon_sales_agent.api_v1_provenance", None)
        self.api = importlib.import_module("reckon_sales_agent.api_v1_provenance")
        self.f = f

    def test_own_prospect(self):
        self.assertEqual(self.api.get_field_origins("P1")["rows"][0]["source"], "typed in by a person")

    def test_old_entry_without_value_shows_the_current_value(self):
        rows = explain_provenance({"email": {"source": "manual"}}, {"email": "now@a.x"})
        self.assertEqual(rows[0]["value"], "now@a.x")

    def test_other_company_and_missing_are_not_found(self):
        for name in ("P2", "nope"):
            with self.assertRaises(self.f.DoesNotExistError):
                self.api.get_field_origins(name)

    def test_role_needed(self):
        self.roles = ["Guest"]
        with self.assertRaises(self.f.PermissionError):
            self.api.get_field_origins("P1")


if __name__ == "__main__":
    unittest.main()
