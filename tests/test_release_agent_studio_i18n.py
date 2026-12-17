"""The Agent Studio home must translate the funnel, lane metrics and activity feed in the browser too (defect D-8)."""
import unittest
from pathlib import Path

JS = (Path(__file__).resolve().parent.parent / "reckon_sales_agent" / "reckon_sales_agent" / "page" / "sales_agent" / "sales_agent.js").read_text(encoding="utf-8")


class AgentStudioTranslationTests(unittest.TestCase):
    def test_server_labels_pass_through_the_browser_translation(self):
        self.assertIn("<span>${e(__(k))}</span>", JS)                  # funnel stage names
        self.assertEqual(JS.count("${e(__(k))}</span>"), 3)             # funnel + two metric lists
        self.assertIn("e(__(a.summary))", JS)                           # activity summaries

    def test_unknown_actions_are_translated_after_prettifying(self):
        self.assertRegex(JS, r"const label = \(a\) => ACTIONS\[a\] \|\| __\(")

    def test_known_actions_have_a_translated_label(self):
        for action in ("leadcapture_switched_on", "leadcapture_switched_off", "library_deleted"):
            self.assertRegex(JS, rf"{action}: __\(")


if __name__ == "__main__":
    unittest.main()
