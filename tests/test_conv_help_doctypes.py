"""Help DocType definitions agree with what the Desk pages and the admin service save (found in sandbox QA)."""
import json
import unittest
from pathlib import Path

from reckon_sales_agent.conversations.helpcenter import admin

ROOT = Path(__file__).parents[1] / "reckon_sales_agent" / "reckon_sales_agent" / "doctype"


def fields(name):
    return {f["fieldname"]: f for f in json.loads((ROOT / name / f"{name}.json").read_text(encoding="utf-8"))["fields"]}


class Definitions(unittest.TestCase):
    def test_portal_colour_takes_a_hex_value(self):
        # The Desk page offers "#2563eb"; a Select of colour names made the save fail on the server.
        field = fields("help_portal")["colour"]
        self.assertEqual(field["fieldtype"], "Data")
        self.assertRegex(field["default"], r"^#[0-9a-fA-F]{6}$")
        self.assertEqual(admin.clean_portal_data({"colour": "#2563eb"})["colour"], "#2563eb")

    def test_every_select_default_is_one_of_its_options(self):
        for doctype in ("help_portal", "help_category", "help_article", "conv_assistant_settings", "conv_knowledge_source"):
            for name, f in fields(doctype).items():
                if f["fieldtype"] == "Select" and f.get("default") not in (None, ""):
                    self.assertIn(f["default"], f["options"].split("\n"), f"{doctype}.{name}")


if __name__ == "__main__":
    unittest.main()
