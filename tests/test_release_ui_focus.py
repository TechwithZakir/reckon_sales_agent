"""Keyboard users must see where focus is on the Sales Agent core pages (combined UI test, defect D-7)."""
import unittest
from pathlib import Path

PAGES = Path(__file__).resolve().parent.parent / "reckon_sales_agent" / "reckon_sales_agent" / "page"


class FocusRingTests(unittest.TestCase):
    def test_the_drive_page_styles_a_visible_focus_ring(self):
        css = (PAGES / "drive_connection" / "drive_connection.css").read_text(encoding="utf-8")
        self.assertIn(":focus-visible", css)
        self.assertIn(".rsa-drive :is(button", css)

    def test_the_health_check_page_does_not_remove_outlines(self):
        for name in ("operations_dashboard.css", "operations_dashboard.js"):
            text = (PAGES / "operations_dashboard" / name).read_text(encoding="utf-8")
            self.assertNotIn("outline: none", text.replace("outline:none", "outline: none"), name)


if __name__ == "__main__":
    unittest.main()
