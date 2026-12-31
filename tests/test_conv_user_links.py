"""A person limited to their own User record (Frappe adds that for employees) must still open shared chats."""

import json
import unittest
from pathlib import Path

from reckon_sales_agent.conversations import permissions

DOCTYPES = Path(__file__).resolve().parents[1] / "reckon_sales_agent" / "reckon_sales_agent" / "doctype"
# Each person's own settings stay limited to that person.
PERSONAL = {"conv_read_state", "conv_notification_pref"}


class UserLinkTests(unittest.TestCase):
    def test_links_to_people_on_shared_records_ignore_user_permissions(self):
        for path in DOCTYPES.glob("*/*.json"):
            name = path.stem
            if not name.startswith(("conv_", "help_", "sales_conversation", "sales_chat_message")) or name in PERSONAL:
                continue
            for field in json.loads(path.read_text(encoding="utf-8")).get("fields", []):
                if field.get("fieldtype") == "Link" and field.get("options") == "User":
                    self.assertEqual(field.get("ignore_user_permissions"), 1, f"{name}.{field['fieldname']}")

    def test_an_agent_may_open_reports_but_not_export_them(self):
        self.assertIn("view_reports", permissions._ROLE_ACTIONS["agent"])
        self.assertNotIn("export", permissions._ROLE_ACTIONS["agent"])


if __name__ == "__main__":
    unittest.main()
