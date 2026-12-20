"""Static checks for the small UI fixes found while writing the Find customers manual chapter."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "reckon_sales_agent" / "reckon_sales_agent"


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class FindCustomersUiFixes(unittest.TestCase):
    def test_lead_count_slider_has_one_class_attribute(self):
        # A second class attribute on one tag is ignored by the browser, which left the slider tiny.
        tag = re.search(r'<input type="range"[^>]*>', read("page/lead_finder/lead_finder.js")).group(0)
        self.assertEqual(tag.count("class="), 1, tag)
        self.assertIn("lfs-w100", tag)

    def test_crm_change_menu_uses_plain_words(self):
        js = read("doctype/sales_prospect/sales_prospect.js")
        self.assertNotIn('options: "set_stage', js)
        for code in ("set_stage", "set_deal_value", "set_probability", "set_close_date", "reassign", "create_task", "add_note"):
            self.assertRegex(js, rf"{code}: __\(")
        # the server still receives the technical action name
        self.assertIn("frame_call({ ...v, action }", js)

    def test_review_page_shows_plain_source_names(self):
        js = read("page/sales_review/sales_review.js")
        self.assertIn("RSA_SOURCE_LABELS", js)
        self.assertIn('source_type", sources(o.source_types)', js)
        self.assertIn("sourceLabel(p.source_type)", js)
        self.assertNotIn('+ e(p.source_type)', js)


if __name__ == "__main__":
    unittest.main()
