"""Data Protection page: form fields and buttons show a keyboard focus ring (found in the erpdev browser pass)."""
import pathlib
import unittest

JS = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent/reckon_sales_agent/page/data_protection/data_protection.js"


class FocusRingTests(unittest.TestCase):
    def test_focus_visible_rule_covers_fields_and_buttons(self):
        src = JS.read_text("utf-8")
        self.assertIn(".rsa-dp :is(button, input, select, textarea, a):focus-visible", src)
        self.assertIn("outline: 3px solid", src)


if __name__ == "__main__":
    unittest.main()
