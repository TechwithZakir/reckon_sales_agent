"""CA1: the backfill patch on a seeded old-style site (conversations without inbox or number, messages without a
conversation), run twice. Proves the logic; CI's migrate job and a copy of production data prove the database side."""
import copy
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_ca1_support as S  # noqa: E402

T0 = datetime(2026, 6, 1, 9, 0)


class Pure(unittest.TestCase):
    def test_inbox_type_and_message_fields(self):
        from reckon_sales_agent.patches import backfill_conversations as B
        self.assertEqual(B.inbox_type_for("Web Chat"), "Website")
        self.assertEqual(B.inbox_type_for("Messenger"), "Messenger")
        self.assertEqual(B.inbox_type_for("SMS"), "API")
        self.assertEqual(B.inbox_type_for(None), "Website")
        self.assertEqual(B.inbox_type_for("Something new"), "Website")
        self.assertEqual(B.missing_prospects(["P2", "P1", "P2", "P3"], ["P1"]), ["P2", "P3"])
        self.assertEqual(B.message_fields("In"), {"message_type": "Incoming", "sender_type": "Contact"})
        self.assertEqual(B.message_fields("Out")["delivery_status"], "Sent")


class Seeded(unittest.TestCase):
    def setUp(self):
        self.w = S.World().install()
        self.addCleanup(self.w.uninstall)
        w = self.w
        w.add("DocType", "Conv Inbox")
        w.add("DocType", "Conv Label")
        for company in ("Acme Ltd", "Other Ltd"):
            w.add("Sales Agent Settings", company, company=company, webchat_enabled=1 if company == "Acme Ltd" else 0,
                  webchat_key="wk-acme" if company == "Acme Ltd" else None, webchat_title="Acme chat", auto_assign=0,
                  chat_agents="")
        # Acme: two conversations created in this order, one already numbered 7 in another company? no: same company.
        w.add("Sales Conversation", "OLD-1", company="Acme Ltd", prospect="P1", status="Open", last_channel="Web Chat",
              display_id=None, inbox=None, creation=T0)
        w.add("Sales Conversation", "OLD-2", company="Acme Ltd", prospect="P2", status="Resolved", last_channel="WhatsApp",
              display_id=None, inbox=None, creation=T0 + timedelta(days=1), _user_tags=",Billing,vip, Billing")
        w.add("Sales Conversation", "OLD-3", company="Other Ltd", prospect="P9", status="Open", last_channel="Email",
              display_id=None, inbox=None, creation=T0)
        w.add("Sales Conversation", "NEW-1", company="Other Ltd", prospect="P8", status="Open", display_id=5, inbox="KEEP", last_channel="Email",
              last_activity_at=T0, source_channel_ref="keep", last_message_preview="keep", creation=T0 + timedelta(days=2))
        w.add("Sales Chat Message", "M1", company="Acme Ltd", prospect="P1", direction="In", channel="Web Chat",
              text="Hi, price?", sent_at=T0, contact_id="visitor-1", conversation=None)
        w.add("Sales Chat Message", "M2", company="Acme Ltd", prospect="P1", direction="Out", channel="Web Chat",
              text="Sure", sent_at=T0 + timedelta(minutes=5), contact_id="visitor-1", conversation=None)
        w.add("Sales Chat Message", "M3", company="Acme Ltd", prospect="P1", direction="In", channel="Web Chat",
              text="Great, thanks", sent_at=T0 + timedelta(minutes=9), contact_id="visitor-1", conversation=None)
        w.add("Sales Chat Message", "M4", company="Acme Ltd", prospect="P2", direction="In", channel="WhatsApp",
              text="Hello", sent_at=T0, contact_id="8801", conversation=None)
        w.add("Sales Chat Message", "M5", company="Acme Ltd", prospect="PX", direction="In", channel="Web Chat",
              text="No lead", sent_at=T0, conversation=None)
        w.add("Tenant User Assignment", "T1", user="a@x.com", company="Acme Ltd", active=1)
        from reckon_sales_agent.patches import backfill_conversations as B
        self.B = B

    def snapshot(self):
        return copy.deepcopy({k: v for k, v in self.w.tables.items() if k not in ("DocType",)})

    def test_first_run(self):
        s = self.B.execute()
        self.assertEqual(s["companies"], 2)
        self.assertEqual(s["orphan_messages"], 1)
        inboxes = {(r["company"], r["channel_type"]): r for r in self.w.rows("Conv Inbox")}
        self.assertEqual(set(inboxes), {("Acme Ltd", "Website"), ("Acme Ltd", "WhatsApp"), ("Other Ltd", "Email")})
        website = inboxes[("Acme Ltd", "Website")]
        self.assertEqual((website["external_ref"], website["title"]), ("wk-acme", "Acme chat"))
        self.assertEqual(website["auto_assignment"], "Off")
        c = self.w.row
        self.assertEqual((c("Sales Conversation", "OLD-1")["display_id"], c("Sales Conversation", "OLD-2")["display_id"]), (1, 2))
        self.assertEqual(c("Sales Conversation", "OLD-3")["display_id"], 6)  # after the highest number in that Company
        self.assertEqual(c("Sales Conversation", "OLD-1")["inbox"], website["name"])
        self.assertEqual(c("Sales Conversation", "OLD-2")["inbox"], inboxes[("Acme Ltd", "WhatsApp")]["name"])
        self.assertEqual(c("Sales Conversation", "OLD-1")["source_channel_ref"], "visitor-1")
        self.assertEqual(c("Sales Conversation", "OLD-1")["last_message_preview"], "Great, thanks")
        self.assertEqual(c("Sales Conversation", "OLD-1")["last_activity_at"], T0 + timedelta(minutes=9))
        self.assertEqual(c("Sales Conversation", "OLD-1")["waiting_since"], T0 + timedelta(minutes=9))
        self.assertIsNone(c("Sales Conversation", "OLD-2").get("waiting_since"))  # resolved: nobody is waiting
        for name, kind in (("M1", "Incoming"), ("M2", "Outgoing"), ("M3", "Incoming")):
            m = c("Sales Chat Message", name)
            self.assertEqual((m["conversation"], m["message_type"], m["private"]), ("OLD-1", kind, 0))
        self.assertEqual(c("Sales Chat Message", "M2")["delivery_status"], "Sent")
        self.assertEqual(c("Sales Chat Message", "M4")["conversation"], "OLD-2")
        self.assertIsNone(c("Sales Chat Message", "M5")["conversation"])

    def test_lead_with_messages_but_no_conversation_gets_one(self):
        """C-2: Home counted leads from their chat messages; the Inbox lists conversations, so it showed none."""
        w = self.w
        w.add("Sales Prospect", "P5", company="Acme Ltd", business_name="Rose Textiles")
        w.add("Sales Prospect", "P6", company="Other Ltd", business_name="Not Acme's lead")
        w.add("Sales Chat Message", "M6", company="Acme Ltd", prospect="P5", direction="In", channel="Web Chat",
              text="Hello there", sent_at=T0, contact_id="visitor-5", conversation=None)
        w.add("Sales Chat Message", "M7", company="Acme Ltd", prospect="P6", direction="In", channel="Web Chat",
              text="Wrong company", sent_at=T0, contact_id="visitor-6", conversation=None)
        s = self.B.execute()
        mine = [r for r in w.rows("Sales Conversation") if r["company"] == "Acme Ltd" and r["prospect"] == "P5"]
        self.assertEqual(len(mine), 1)
        self.assertEqual((mine[0]["title"], mine[0]["status"]), ("Rose Textiles", "Open"))
        self.assertTrue(mine[0]["display_id"] and mine[0]["inbox"])
        self.assertEqual(w.row("Sales Chat Message", "M6")["conversation"], mine[0]["name"])
        self.assertEqual(mine[0]["waiting_since"], T0)
        self.assertFalse([r for r in w.rows("Sales Conversation") if r["prospect"] == "P6"])  # never across Companies
        self.assertEqual(s["created"], 1)
        again = self.B.execute()
        self.assertEqual(again["created"], 0)

    def test_old_tags_become_labels_once(self):
        s = self.B.execute()
        titles = sorted(r["title"] for r in self.w.rows("Conv Label") if r["company"] == "Acme Ltd")
        self.assertEqual(titles, ["Billing", "vip"])
        self.assertEqual(s["labels"], 2)
        links = [r for r in self.w.rows("Conv Conversation Label") if r["conversation"] == "OLD-2"]
        self.assertEqual(len(links), 2)
        self.assertEqual(sorted(self.w.row("Sales Conversation", "OLD-2")["labels_text"].split(", ")), ["Billing", "vip"])
        self.assertEqual(self.w.row("Sales Conversation", "OLD-2")["_user_tags"], ",Billing,vip, Billing")  # old tags stay
        self.assertEqual([r for r in self.w.rows("Conv Label") if r["company"] == "Other Ltd"], [])

    def test_existing_values_are_never_overwritten(self):
        self.B.execute()
        kept = self.w.row("Sales Conversation", "NEW-1")
        self.assertEqual((kept["display_id"], kept["inbox"], kept["source_channel_ref"], kept["last_message_preview"]),
                         (5, "KEEP", "keep", "keep"))

    def test_second_run_changes_nothing(self):
        self.B.execute()
        before = self.snapshot()
        s = self.B.execute()
        self.assertEqual((s["inboxes"], s["conversations"], s["messages"]), (0, 0, 0))
        self.assertEqual(before, self.snapshot())

    def test_numbers_are_unique_per_company(self):
        self.B.execute()
        for company in ("Acme Ltd", "Other Ltd"):
            ids = [r["display_id"] for r in self.w.rows("Sales Conversation") if r["company"] == company]
            self.assertEqual(len(ids), len(set(ids)))

    def test_no_inbox_doctype_yet_is_a_clean_no_op(self):
        self.w.tables["DocType"].clear()
        self.assertEqual(self.B.execute(), {})
        self.assertIsNone(self.w.row("Sales Conversation", "OLD-1")["display_id"])

    def test_old_chat_agents_setting_becomes_least_busy_and_online(self):
        self.w.row("Sales Agent Settings", "Acme Ltd").update(auto_assign=1, chat_agents="a@x.com")
        self.w.add("User", "a@x.com", enabled=1)
        self.B.execute()
        website = next(r for r in self.w.rows("Conv Inbox") if r["company"] == "Acme Ltd" and r["channel_type"] == "Website")
        self.assertEqual(website["auto_assignment"], "Least busy")
        self.assertEqual([(r["user"], r["status"]) for r in self.w.rows("Conv Agent Status")], [("a@x.com", "Online")])


if __name__ == "__main__":
    unittest.main()
