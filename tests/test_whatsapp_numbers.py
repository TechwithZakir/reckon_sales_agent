"""One Company with several WhatsApp numbers: each stays in its own inbox and answers from itself (fakes only)."""


import test_conv_es3 as E
from test_conv_es3 import CO_A, CO_B, RTL, TOK_A


class TwoNumbers(E.Base):
    """The system provider gave RTL the shared account; RTL then connects a second number of its own."""

    def setUp(self):
        super().setUp()
        w = self.w
        w.add("WhatsApp Account", "Default WhatsApp - RTL", phone_id="99999999", business_id="88888888")
        w.add("WhatsApp Account", "RTL second", phone_id="55555555", business_id="66666666")
        w.add("Sales WhatsApp Connection", "C-second", company=RTL, status="Connected", phone_number_id="55555555",
              waba_id="66666666", whatsapp_account="RTL second", display_phone="+880 1700 000002")
        from reckon_sales_agent.agents import whatsapp_signup
        previous = whatsapp_signup.connection_for_account

        def connection_for_account(account):
            if account == "RTL second":
                return whatsapp_signup.Connection(RTL, "55555555", "66666666", "Connected", TOK_A)
            return previous(account)
        whatsapp_signup.connection_for_account = connection_for_account
        self.addCleanup(setattr, whatsapp_signup, "connection_for_account", previous)
        from reckon_sales_agent.conversations import wa_numbers
        self.N = wa_numbers

    def test_the_main_number_keeps_the_shared_path_and_the_second_uses_its_own(self):
        self.assertEqual(self.C.route_for(RTL).kind, self.C.SHARED)
        self.assertEqual(self.C.route_for(RTL, "RTL second").kind, self.C.OWN)
        self.C.send(RTL, "+8801700000001", "Hello", None, client=self.client, account="RTL second")
        self.assertIn("/55555555/messages", self.t.calls[0][1])

    def test_only_another_number_of_the_same_company_counts_as_extra(self):
        self.assertEqual(self.N.extra_account(RTL, "RTL second"), "RTL second")
        self.assertIsNone(self.N.extra_account(RTL, "Default WhatsApp - RTL"))   # the main one
        self.assertIsNone(self.N.extra_account(RTL, "WA-A"))                     # another Company's
        self.assertIsNone(self.N.extra_account(CO_B, "RTL second"))

    def test_a_reply_leaves_from_the_number_the_customer_wrote_to(self):
        from reckon_sales_agent.conversations.channels import whatsapp
        seen = []
        original, shared = self.C.send, whatsapp.shared_send
        self.C.send = lambda *a, **k: seen.append(k.get("account")) or "own-id"
        whatsapp.shared_send = lambda *a: seen.append("shared") or "shared-id"
        self.addCleanup(setattr, self.C, "send", original)
        self.addCleanup(setattr, whatsapp, "shared_send", shared)
        whatsapp.default_send(RTL, "88017", "Hi", None, account="RTL second")
        whatsapp.default_send(RTL, "88017", "Hi", None, account="Default WhatsApp - RTL")
        self.assertEqual(seen, ["RTL second", "shared"])

    def test_a_disconnected_second_number_never_answers_from_the_main_one(self):
        from reckon_sales_agent.conversations.channels import whatsapp
        from reckon_sales_agent.conversations.errors import ChannelError
        self.w.row("Sales WhatsApp Connection", "C-second")["status"] = "Disconnected"
        shared = whatsapp.shared_send
        whatsapp.shared_send = lambda *a: self.fail("answered from the main number")
        self.addCleanup(setattr, whatsapp, "shared_send", shared)
        with self.assertRaises(ChannelError):
            whatsapp.default_send(RTL, "88017", "Hi", None, account="RTL second")

    def test_incoming_messages_on_the_second_number_reach_the_company(self):
        from reckon_sales_agent.conversations import wa_routing
        self.assertEqual(wa_routing.company_for_account("RTL second"), RTL)
        self.assertEqual(wa_routing.company_for_account("Default WhatsApp - RTL"), RTL)
        self.assertEqual(wa_routing.company_for_account("WA-A"), CO_A)

    def test_the_second_number_gets_its_own_inbox_and_the_main_one_keeps_its_own(self):
        import frappe

        from reckon_sales_agent.conversations import intake, service
        lock = service._company_lock
        service._company_lock = lambda company: None
        self.addCleanup(setattr, service, "_company_lock", lock)
        self.w.add("Conv Inbox", "MAIN", company=RTL, channel_type="WhatsApp", enabled=1,
                   external_ref="Default WhatsApp - RTL")
        second = intake.default_inbox(RTL, "WhatsApp", "RTL second")
        self.assertNotEqual(second, "MAIN")
        self.assertEqual(intake.default_inbox(RTL, "WhatsApp", "RTL second"), second)
        self.assertEqual(intake.default_inbox(RTL, "WhatsApp", "Default WhatsApp - RTL"), "MAIN")
        self.assertEqual(intake.default_inbox(RTL, "WhatsApp"), "MAIN")
        row = frappe.db.get_value("Conv Inbox", second, ["title", "whatsapp_account", "assistant_mode"], as_dict=True)
        self.assertEqual((row["whatsapp_account"], row["assistant_mode"]), ("RTL second", "Off"))
        self.assertIn("+880 1700 000002", row["title"])
