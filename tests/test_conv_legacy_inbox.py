"""Conversations made by the older campaign-reply path had no inbox, so agent roles (who only see the inboxes they are
members of) never saw them. They are now filed in the Company's default inbox when made, and a patch files the old ones."""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_ca1_support as S  # noqa: E402

T0 = datetime(2026, 6, 1, 9, 0)


class LegacyInbox(unittest.TestCase):
    def setUp(self):
        self.w = w = S.World().install()
        self.addCleanup(w.uninstall)
        w.add("DocType", "Conv Inbox")
        w.add("DocType", "Conv Label")
        w.add("DocType", "Tenant User Assignment")
        for company in ("Acme Ltd", "Other Ltd"):
            w.add("Sales Agent Settings", company, company=company, webchat_enabled=0, auto_assign=0, chat_agents="")
            w.add("Tenant User Assignment", f"T-{company}", user=f"agent@{company[:4].lower()}.com", company=company, active=1)
            w.add("Sales Prospect", f"P-{company}", company=company, business_name=f"Lead of {company}")
        self.made = []  # the fake keeps no child rows, so each inbox's members are recorded as it is made
        w.before_insert["Conv Inbox"] = lambda doc: self.made.append([m["user"] for m in doc.get("members") or []])

    def agent_sees(self, company, user, name):
        from reckon_sales_agent.conversations import permissions as P
        from reckon_sales_agent.conversations.types import UserCtx

        names = [n for d, n in self.w.inserted if d == "Conv Inbox"]
        self.members = dict(zip(names, self.made, strict=True))
        member_of = tuple(i["name"] for i in self.w.rows("Conv Inbox") if i["company"] == company
                          and user in self.members.get(i["name"], []))
        ctx = UserCtx(user=user, company=company, role="agent", teams=(), inboxes=member_of)
        modes = {i["name"]: i.get("visibility_mode") for i in self.w.rows("Conv Inbox")}
        return P.row_visible(P.visibility_groups(ctx, modes), dict(self.w.row("Sales Conversation", name)))

    def test_new_legacy_conversation_is_filed_in_a_default_inbox_and_numbered(self):
        from reckon_sales_agent.agents import conversations

        doc = conversations.get("Acme Ltd", "P-Acme Ltd", channel="Email")
        row = self.w.row("Sales Conversation", doc.name)
        inbox = self.w.row("Conv Inbox", row["inbox"])
        self.assertEqual((inbox["company"], inbox["channel_type"]), ("Acme Ltd", "Email"))
        self.assertEqual(row["display_id"], 1)
        again = conversations.get("Acme Ltd", "P-Acme Ltd", channel="Email")
        self.assertEqual(again.name, doc.name)
        self.assertEqual(len([r for r in self.w.rows("Conv Inbox") if r["company"] == "Acme Ltd"]), 1)

    def test_agent_of_the_company_sees_it_and_agent_of_another_company_does_not(self):
        from reckon_sales_agent.agents import conversations

        doc = conversations.get("Acme Ltd", "P-Acme Ltd", channel="Email")
        self.assertTrue(self.agent_sees("Acme Ltd", "agent@acme.com", doc.name))
        self.assertFalse(self.agent_sees("Other Ltd", "agent@othe.com", doc.name))

    def test_patch_files_old_conversations_per_company_and_is_idempotent(self):
        w = self.w
        w.add("Sales Conversation", "OLD-A", company="Acme Ltd", prospect="P-Acme Ltd", status="Open", last_channel="Email",
              display_id=None, inbox=None, creation=T0)
        w.add("Sales Conversation", "OLD-B", company="Other Ltd", prospect="P-Other Ltd", status="Open", last_channel=None,
              display_id=None, inbox=None, creation=T0)
        from reckon_sales_agent.patches import fill_missing_conversation_inbox as patch

        patch.execute()
        a, b = w.row("Sales Conversation", "OLD-A"), w.row("Sales Conversation", "OLD-B")
        self.assertEqual(w.row("Conv Inbox", a["inbox"])["company"], "Acme Ltd")
        self.assertEqual(w.row("Conv Inbox", b["inbox"])["company"], "Other Ltd")  # never another Company's inbox
        self.assertTrue(a["display_id"] and b["display_id"])
        self.assertTrue(self.agent_sees("Acme Ltd", "agent@acme.com", "OLD-A"))
        self.assertFalse(self.agent_sees("Other Ltd", "agent@othe.com", "OLD-A"))
        before = {k: dict(v) for k, v in w.tables["Sales Conversation"].items()}
        inboxes = len(w.rows("Conv Inbox"))
        patch.execute()
        self.assertEqual(before, {k: dict(v) for k, v in w.tables["Sales Conversation"].items()})
        self.assertEqual(inboxes, len(w.rows("Conv Inbox")))

    def test_old_conversation_without_inbox_is_filed_when_touched(self):
        from reckon_sales_agent.agents import conversations

        self.w.add("Sales Conversation", "OLD-C", company="Acme Ltd", prospect="P-Acme Ltd", status="Open", display_id=4,
                   inbox=None, creation=T0)
        conversations.get("Acme Ltd", "P-Acme Ltd", channel="Email")
        row = self.w.row("Sales Conversation", "OLD-C")
        self.assertTrue(row["inbox"])
        self.assertEqual(row["display_id"], 4)


if __name__ == "__main__":
    unittest.main()
