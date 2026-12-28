"""Two Facebook Pages in one Company: each gets its own inbox, so a reply leaves from the Page written to (fakes only)."""

import unittest

import test_conv_es3 as E
from test_conv_es3 import RTL


class TwoPages(E.Base):
    def setUp(self):
        super().setUp()
        w = self.w
        w.add("Sales Social Account", "PAGE-1", company=RTL, platform="Facebook Page", account_id="111", account_name="Shop One")
        w.add("Sales Social Account", "PAGE-2", company=RTL, platform="Facebook Page", account_id="222", account_name="Shop Two")
        w.add("Conv Inbox", "OLD", company=RTL, channel_type="Messenger", enabled=1, social_account="PAGE-1")
        from reckon_sales_agent.conversations import service
        lock = service._company_lock
        service._company_lock = lambda company: None
        self.addCleanup(setattr, service, "_company_lock", lock)

    def test_the_bound_page_keeps_its_inbox_and_another_page_gets_its_own(self):
        import frappe

        from reckon_sales_agent.conversations import intake

        self.assertEqual(intake.default_inbox(RTL, "Messenger", "111"), "OLD")
        second = intake.default_inbox(RTL, "Messenger", "222")
        self.assertNotEqual(second, "OLD")
        self.assertEqual(intake.default_inbox(RTL, "Messenger", "222"), second)
        row = frappe.db.get_value("Conv Inbox", second, ["social_account", "title", "assistant_mode"], as_dict=True)
        self.assertEqual((row["social_account"], row["assistant_mode"]), ("PAGE-2", "Off"))
        self.assertIn("Shop Two", row["title"])

    def test_an_unknown_page_id_still_uses_the_company_inbox(self):
        from reckon_sales_agent.conversations import intake

        self.assertEqual(intake.default_inbox(RTL, "Messenger", "999"), "OLD")


if __name__ == "__main__":
    unittest.main()
