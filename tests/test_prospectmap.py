"""MAP1 coverage view: aggregation, caps, gaps, CSV safety (pure) and the API over a small fake Frappe."""
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from reckon_sales_agent.prospectmap import aggregate as ag  # noqa: E402
from reckon_sales_agent.prospectmap.places import ALIASES, PLACES, coords_for  # noqa: E402


def row(city, industry, status="Pending", score=None):
    return {"city": city, "industry": industry, "review_status": status, "fit_score": score}


class AggregateTests(unittest.TestCase):
    def test_counts_by_city_and_type_are_case_and_space_insensitive(self):
        c = ag.build_coverage([row("Dhaka", "Bakery"), row(" dhaka ", "bakery"), row("Dhaka", "Grocery"),
                               row("Sylhet", "Bakery")])
        self.assertEqual(c["total"], 4)
        self.assertEqual([x["city"] for x in c["cities"]], ["Dhaka", "Sylhet"])
        dhaka = c["cities"][0]
        self.assertEqual(dhaka["total"], 3)
        by_cat = {cell["category"]: cell["total"] for cell in dhaka["cells"]}
        self.assertEqual(by_cat, {"Bakery": 2, "Grocery": 1})

    def test_status_and_fit_bands(self):
        c = ag.build_coverage([row("Dhaka", "A", "Approved", 80), row("Dhaka", "A", "Rejected", 20),
                               row("Dhaka", "A", "Pending", 55), row("Dhaka", "A", "Pending", None)])
        cell = c["cities"][0]["cells"][0]
        self.assertEqual(cell["status"], {"Pending": 2, "Approved": 1, "Deferred": 0, "Rejected": 1})
        self.assertEqual(cell["band"], {"high": 1, "medium": 1, "low": 1, "unscored": 1})

    def test_empty_values_get_plain_labels(self):
        c = ag.build_coverage([row("", ""), row(None, None)])
        self.assertEqual(c["cities"][0]["city"], "No city")
        self.assertEqual(c["categories"], ["No type"])

    def test_caps_cities_and_categories_and_reports_hidden(self):
        rows = [row(f"City{i}", f"Type{i % 30}") for i in range(60)]
        c = ag.build_coverage(rows)
        self.assertEqual(len(c["cities"]), ag.MAX_CITIES)
        self.assertEqual(c["hidden_cities"], 60 - ag.MAX_CITIES)
        self.assertLessEqual(len(c["categories"]), ag.MAX_CATEGORIES + 1)
        self.assertIn(ag.OTHER, c["categories"])
        self.assertTrue(all(len(line["cells"]) == len(c["categories"]) for line in c["cities"]))

    def test_heat_levels(self):
        self.assertEqual(ag.heat_level(0, 10), 0)
        self.assertEqual(ag.heat_level(1, 10), 1)
        self.assertEqual(ag.heat_level(10, 10), 4)
        self.assertEqual(ag.heat_level(1, 1), 4)
        self.assertTrue(all(0 <= ag.heat_level(n, 7) <= 4 for n in range(0, 8)))

    def test_gaps_list_searched_cities_with_few_prospects(self):
        rows = [row("Dhaka", "A")] * 6 + [row("Sylhet", "A")] * 2
        c = ag.build_coverage(rows, ["Dhaka", "sylhet", "Khulna", "Khulna", ""])
        self.assertEqual(c["gaps"], [{"place": "Khulna", "count": 0}, {"place": "sylhet", "count": 2}])

    def test_empty_input(self):
        c = ag.build_coverage([])
        self.assertEqual((c["total"], c["cities"], c["maximum"]), (0, [], 0))

    def test_csv_has_header_rows_and_blocks_formula_injection(self):
        c = ag.build_coverage([row("=cmd|' /C calc'!A0", "Bakery", "Approved", 90), row("Dhaka", "Bakery")])
        lines = ag.to_csv(c).strip().split("\n")
        self.assertTrue(lines[0].startswith("City,Business type,Prospects"))
        self.assertEqual(len(lines), 3)
        self.assertTrue(any(line.startswith("'=cmd") for line in lines))
        self.assertFalse(any(line.startswith("=") for line in lines))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.roles = ["Reckon Sales Agent User"]
        self.calls = []
        f = types.ModuleType("frappe")
        f.PermissionError = type("PermissionError", (Exception,), {})
        f.session = types.SimpleNamespace(user="u@acme.example")
        f.get_roles = lambda: self.roles
        f._ = lambda s: s
        f.whitelist = lambda **kw: (lambda fn: fn)

        def throw(msg, exc=Exception):
            raise exc(msg)

        f.throw = throw
        data = {"Sales Prospect": [
            {"company": "Acme Ltd", "city": "Dhaka", "industry": "Bakery", "review_status": "Pending", "fit_score": 80},
            {"company": "Acme Ltd", "city": "Dhaka", "industry": "Bakery", "review_status": "Rejected", "fit_score": 10},
            {"company": "Other Ltd", "city": "Dhaka", "industry": "Bakery", "review_status": "Pending", "fit_score": 90}],
            "Sales Discovery Campaign": [{"company": "Acme Ltd", "locations": "Khulna\nDhaka"},
                                         {"company": "Other Ltd", "locations": "Rajshahi"}]}

        def get_all(dt, filters=None, fields=None, limit=None, pluck=None):
            self.calls.append((dt, dict(filters or {})))
            out = [r for r in data[dt] if r["company"] == filters["company"]]
            st = (filters or {}).get("review_status")
            if isinstance(st, str):
                out = [r for r in out if r["review_status"] == st]
            elif isinstance(st, list):
                out = [r for r in out if r["review_status"] != st[1]]
            return [r["locations"] for r in out] if pluck else out

        f.get_all = get_all
        tenant = types.ModuleType("reckon_sales_agent.tenant")
        tenant.current_company = lambda: "Acme Ltd"
        p = patch.dict(sys.modules, {"frappe": f, "reckon_sales_agent.tenant": tenant})
        p.start()
        self.addCleanup(p.stop)
        sys.modules.pop("reckon_sales_agent.api_v1_prospectmap", None)
        self.addCleanup(sys.modules.pop, "reckon_sales_agent.api_v1_prospectmap", None)
        self.api = importlib.import_module("reckon_sales_agent.api_v1_prospectmap")
        self.f = f

    def test_only_the_users_company_is_counted(self):
        c = self.api.get_coverage()
        self.assertEqual(c["total"], 2)
        self.assertEqual([g["place"] for g in c["gaps"]], ["Khulna", "Dhaka"])  # Rajshahi belongs to the other Company
        self.assertTrue(all(call[1]["company"] == "Acme Ltd" for call in self.calls))

    def test_status_filter_and_bad_status_ignored(self):
        self.assertEqual(self.api.get_coverage("Rejected")["total"], 1)
        self.assertEqual(self.api.get_coverage("Bogus; DROP")["total"], 2)

    def test_csv_is_for_the_company_only(self):
        text = self.api.get_coverage_csv()
        self.assertIn("Dhaka,Bakery,2", text)
        self.assertNotIn("Rajshahi", text)

    def test_roles(self):
        self.roles = ["Guest"]
        with self.assertRaises(self.f.PermissionError):
            self.api.get_coverage()
        with self.assertRaises(self.f.PermissionError):
            self.api.get_coverage_csv()

    def test_empty_company(self):
        self.api.current_company = lambda: "Nobody Ltd"
        self.assertEqual(self.api.get_coverage()["total"], 0)


class Places(unittest.TestCase):
    def test_known_names_and_spellings_are_placed(self):
        for name in ("Dhaka", " chittagong ", "Comilla", "Uttara, Dhaka", "Gazipur District", "Cox's Bazar"):
            self.assertIsNotNone(coords_for(name), name)
        self.assertEqual(coords_for("Chittagong"), coords_for("Chattogram"))

    def test_unknown_or_empty_places_are_not_guessed(self):
        for name in ("No city", "", None, "Bangladesh (remote service in other cities)", "International clients"):
            self.assertIsNone(coords_for(name), name)

    def test_every_alias_points_to_a_place_and_every_position_is_valid(self):
        self.assertTrue(set(ALIASES.values()) <= set(PLACES))
        self.assertTrue(all(-90 <= la <= 90 and -180 <= lo <= 180 for la, lo in PLACES.values()))

    def test_coverage_rows_carry_a_position(self):
        out = ag.build_coverage([{"city": "Dhaka", "industry": "x"}, {"city": "Nowhere", "industry": "x"}])
        positions = {line["city"]: line["position"] for line in out["cities"]}
        self.assertEqual(positions["Nowhere"], None)
        self.assertEqual(len(positions["Dhaka"]), 2)


if __name__ == "__main__":
    unittest.main()
