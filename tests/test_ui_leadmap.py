"""Coverage Map polish: empty states, phone width, keyboard, plain errors, Bangla (static, no bench)."""
import csv
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
JS = (ROOT / "reckon_sales_agent" / "reckon_sales_agent" / "page" / "prospect_map" / "prospect_map.js").read_text(encoding="utf-8")
CSV = ROOT / "reckon_sales_agent" / "translations" / "leadmap_bn.csv"


class CoverageMapUi(unittest.TestCase):
    def test_empty_states_offer_one_next_step(self):
        for needle in ("cov-find", "cov-all", "Find customers", "Show all prospects"):
            self.assertIn(needle, JS)

    def test_loading_and_error_states_are_plain(self):
        self.assertIn("Loading your prospects", JS)
        self.assertIn('role="alert"', JS)
        self.assertIn(".catch(", JS)
        self.assertIn("silent: true", JS)
        self.assertNotRegex(JS, r"r\.exc|exc_type|_server_messages|\.responseText")

    def test_phone_width_and_keyboard(self):
        self.assertIn("flex-wrap: wrap", JS)
        self.assertIn("overflow-x: auto", JS)
        self.assertIn("min-height: 40px", JS)
        self.assertIn("focus-visible", JS)
        self.assertIn('tabindex="0"', JS)
        self.assertRegex(JS, r'<select[^>]*aria-label')

    def test_reads_use_get_and_no_google_map(self):
        for m in re.finditer(r"frappe\s*\.call\(\{[^}]*?get_\w+[^}]*\}", JS):
            self.assertIn('type: "GET"', m.group(0))
        for bad in ("maps.googleapis", "google.maps"):
            self.assertNotIn(bad, JS.lower())

    def test_map_view_tab(self):
        for needle in ("Map view", "Table view", 'role="tablist"', "leaflet.bundle.js", "not at street addresses", "default_tile", "tile.url"):
            self.assertIn(needle, JS)

    def test_every_new_string_has_a_bangla_translation(self):
        rows = list(csv.reader(CSV.read_text(encoding="utf-8").splitlines()))
        self.assertGreaterEqual(len(rows), 9)
        for en, bn in rows:
            self.assertTrue(bn.strip(), en)
            self.assertEqual(sorted(re.findall(r"\{\d+\}", en)), sorted(re.findall(r"\{\d+\}", bn)), en)
            self.assertIn(en.replace("...", "..."), JS.replace("\\'", "'"), en)
