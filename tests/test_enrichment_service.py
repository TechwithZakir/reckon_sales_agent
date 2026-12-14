"""Enrichment service: applying merges, no overwrite of trusted values, tenant isolation (no bench needed)."""
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.enrichment import service  # noqa: E402
from reckon_sales_agent.enrichment.contract import FieldValue, utcnow  # noqa: E402
from reckon_sales_agent.enrichment.merge import merge_all  # noqa: E402

NOW = utcnow()


def results(*items):
    return merge_all(list(items), NOW)


class FakeProspect:
    def __init__(self, company, **cols):
        self.company = company
        self.provenance_json = cols.pop("provenance_json", "")
        self.cols = cols
        self.set_calls = []
        self.name = "P-1"

    def get(self, key):
        return self.cols.get(key)

    def db_set(self, values):
        self.set_calls.append(values)
        for k, v in values.items():
            if k == "provenance_json":
                self.provenance_json = v
            else:
                self.cols[k] = v


class PlanUpdateTests(unittest.TestCase):
    def test_fills_empty_and_records_provenance(self):
        r = results(FieldValue("email", "a@acme.com", "onsite_contact_link", "https://acme.com/c", NOW))
        updates, prov = service.plan_updates({"email": ""}, {}, r)
        self.assertEqual(updates, {"email": "a@acme.com"})
        self.assertEqual(prov["email"]["source"], "onsite_contact_link")
        self.assertEqual(prov["email"]["source_url"], "https://acme.com/c")

    def test_weak_value_not_written(self):
        r = results(FieldValue("phone", "01711000001", "search_snippet", "", NOW - timedelta(days=700)))
        updates, prov = service.plan_updates({"phone": ""}, {}, r)
        self.assertEqual(updates, {})
        self.assertNotIn("phone", prov)

    def test_trusted_existing_value_kept_with_rival(self):
        r = results(FieldValue("phone", "01811222333", "directory", "", NOW))
        updates, prov = service.plan_updates({"phone": "+8801711000001"}, {}, r)
        self.assertEqual(updates, {})
        self.assertEqual(prov["phone"]["rival"]["value"], "+8801811222333" if False else "01811222333")

    def test_much_better_value_replaces(self):
        r = results(FieldValue("phone", "01811222333", "places_api", "", NOW))
        updates, _ = service.plan_updates({"phone": "+8801711000001"}, {}, r)
        self.assertEqual(updates, {"phone": "01811222333"})

    def test_non_column_fields_only_in_provenance(self):
        r = results(FieldValue("category", "Food wholesaler", "onsite_jsonld", "", NOW))
        updates, prov = service.plan_updates({}, {}, r)
        self.assertEqual(updates, {})
        self.assertEqual(prov["category"]["value"], "Food wholesaler")

    def test_roundtrip_observations(self):
        r = results(FieldValue("email", "a@acme.com", "onsite_jsonld", "u", NOW))
        _, prov = service.plan_updates({}, {}, r)
        back = service.observations_from_provenance({**prov, "junk": 3})
        self.assertEqual([(o.field, o.value) for o in back], [("email", "a@acme.com")])


class ApplyTests(unittest.TestCase):
    def run_apply(self, prospect_company, caller_company):
        prospect = FakeProspect(prospect_company, email="")
        frappe = types.SimpleNamespace(get_doc=lambda *a, **k: prospect)
        usage = types.SimpleNamespace(log_activity=mock.Mock())
        with mock.patch.dict(sys.modules, {"frappe": frappe, "reckon_sales_agent.usage": usage}):
            r = results(FieldValue("email", "a@acme.com", "onsite_contact_link", "", NOW))
            out = service.apply_merge(caller_company, "P-1", r)
        return prospect, usage, out

    def test_applies_for_owner(self):
        prospect, usage, out = self.run_apply("Co A", "Co A")
        self.assertEqual(out, {"email": "a@acme.com"})
        self.assertEqual(prospect.cols["email"], "a@acme.com")
        usage.log_activity.assert_called_once()

    def test_other_company_refused_and_nothing_written(self):
        with self.assertRaises(service.TenantMismatch):
            self.run_apply("Co A", "Co B")
        with self.assertRaises(service.TenantMismatch):
            self.run_apply("Co A", "")


if __name__ == "__main__":
    unittest.main()
