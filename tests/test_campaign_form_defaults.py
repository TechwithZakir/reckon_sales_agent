"""The new Sales Campaign form must start with the two example steps, even though Frappe adds one blank row."""
import pathlib
import unittest

JS = pathlib.Path(__file__).resolve().parents[1].joinpath(
    "reckon_sales_agent", "reckon_sales_agent", "doctype", "sales_campaign", "sales_campaign.js")


class CampaignFormDefaults(unittest.TestCase):
    def test_blank_row_counts_as_empty(self):
        src = JS.read_text(encoding="utf-8")
        onload = src.split("refresh(frm)")[0]
        self.assertIn("every((r) => !r.subject_template && !r.body_template)", onload)
        self.assertIn('frm.clear_table("steps")', onload)
        self.assertIn("frm.is_new() && blank", onload)


if __name__ == "__main__":
    unittest.main()
