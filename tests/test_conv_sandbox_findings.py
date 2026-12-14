"""Defects found on the sandbox (2026-12-14): the inbox list collapsed when the icon rail was folded, and the inbox audit
line passed a name where an object was needed."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1] / "reckon_sales_agent"


class Findings(unittest.TestCase):
    def test_wide_screen_panes_have_their_own_grid_column(self):
        css = (ROOT / "public" / "css" / "conv.css").read_text(encoding="utf-8")
        block = re.search(r"@media \(min-width: 1100px\) \{([^}]*\}[^}]*\}[^}]*\}[^}]*\})", css)
        self.assertIsNotNone(block, "the wide-screen column pinning is missing")
        for n, pane in enumerate(("rail", "list", "thread", "details"), start=1):
            self.assertIn(f".cv > .cv-{pane} {{ grid-column: {n}; }}", block.group(1))

    def test_the_inbox_audit_line_passes_an_object_with_doctype_and_name(self):
        src = (ROOT / "api_v1_conversations_inboxes.py").read_text(encoding="utf-8")
        self.assertIn('SimpleNamespace(doctype="Conv Inbox", name=inbox)', src)


if __name__ == "__main__":
    unittest.main()
