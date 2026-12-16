"""Territory picker polish in Find customers: states, phone width, keyboard, Bangla (static, no bench)."""
import csv
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
PAGE = ROOT / "reckon_sales_agent" / "reckon_sales_agent" / "page" / "lead_finder"
JS = (PAGE / "lead_finder.js").read_text(encoding="utf-8")
CSS = (PAGE / "lead_finder.css").read_text(encoding="utf-8")
CSV = ROOT / "reckon_sales_agent" / "translations" / "leadterr_bn.csv"


class TerritoryUi(unittest.TestCase):
    def test_states_are_plain_with_try_again(self):
        for needle in ("lfs-terr-retry", "Try again", "No place chosen yet", "No business type chosen yet", 'role="alert"'):
            self.assertIn(needle, JS)
        self.assertIn(".catch(", JS)
        self.assertIn("silent: true", JS)
        self.assertNotRegex(JS, r"r\.exc|exc_type|_server_messages|\.responseText")

    def test_catalog_read_uses_get(self):
        m = re.search(r"frappe\.call\(\{[^}]*territory_catalog[^}]*\}", JS)
        self.assertIsNotNone(m)
        self.assertIn('type: "GET"', m.group(0))
        self.assertNotIn("company", m.group(0).lower())
        for bad in ("maps.googleapis", "google.maps"):
            self.assertNotIn(bad, JS.lower())

    def test_phone_width_and_keyboard(self):
        self.assertIn("min-height: 40px", CSS)
        self.assertIn("focus-visible", CSS)
        self.assertIn("max-width: 480px", CSS)
        for cls in ("lfs-pick-div", "lfs-pick-dist", "lfs-pick-area", "lfs-pick-city", "lfs-pick-country"):
            self.assertRegex(JS, cls + r'" aria-label')
        self.assertIn("aria-pressed", JS)

    def test_every_new_string_has_a_bangla_translation(self):
        rows = list(csv.reader(CSV.read_text(encoding="utf-8").splitlines()))
        self.assertGreaterEqual(len(rows), 7)
        for en, bn in rows:
            self.assertTrue(bn.strip(), en)
            self.assertEqual(sorted(re.findall(r"\{\d+\}", en)), sorted(re.findall(r"\{\d+\}", bn)), en)
            self.assertIn(en, JS, en)
