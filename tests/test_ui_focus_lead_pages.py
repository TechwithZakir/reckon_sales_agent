"""Lead Agent pages: every field, link and button shows a keyboard focus ring (found in the combined erpdev pass, 2026-12-17)."""
import pathlib
import unittest

PAGES = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent/reckon_sales_agent/page"
ROUTES = {
    "sales_review": "sales-review",
    "capture_studio": "capture-studio",
    "lead_finder": "lead-finder",
    "lead_capture_tokens": "lead-capture-tokens",
    "sales_analytics": "sales-analytics",
}


class FocusRingTests(unittest.TestCase):
    def test_each_page_has_a_focus_visible_rule(self):
        for folder, route in ROUTES.items():
            src = (PAGES / folder / f"{folder}.js").read_text("utf-8")
            self.assertIn(f'id="rsa-focus-{route}"', src, folder)
            self.assertIn(f'[data-page-route="{route}"] :is(button, input, select, textarea, a, th[tabindex]):focus-visible', src, folder)
            self.assertIn("outline: 3px solid", src, folder)


if __name__ == "__main__":
    unittest.main()
