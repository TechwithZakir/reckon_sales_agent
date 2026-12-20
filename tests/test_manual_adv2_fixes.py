"""Fixes found while writing the Advanced (part 2) manual chapter."""
import unittest
from pathlib import Path

DOCTYPES = Path(__file__).resolve().parents[1] / "reckon_sales_agent" / "reckon_sales_agent" / "doctype"


class ManualAdvanced2Fixes(unittest.TestCase):
    def test_cancel_job_button_is_not_offered_on_an_unsaved_task(self):
        js = (DOCTYPES / "sales_discovery_job" / "sales_discovery_job.js").read_text(encoding="utf-8")
        line = next(row for row in js.splitlines() if "\"Queued\", \"Running\"" in row and "includes" in row)
        self.assertIn("!frm.is_new()", line)


if __name__ == "__main__":
    unittest.main()
