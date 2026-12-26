"""The sales journey: what the writer is told, and how an exchange moves the sale on (no bench)."""
import json
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_ca1_support as S  # noqa: E402

A, B = "Acme Ltd", "Other Ltd"
SLOT = datetime(2026, 12, 15, 15, 0)    # a Tuesday
STATUSES = (("Qualification", "Open", 1), ("Demo/Making", "Ongoing", 2), ("Proposal/Quotation", "Ongoing", 3),
            ("Negotiation", "Ongoing", 4), ("Ready to Close", "Ongoing", 5), ("Won", "Won", 6), ("Lost", "Lost", 7))


class Base(unittest.TestCase):
    def setUp(self):
        self.w = S.World().standard_site().install()
        from reckon_sales_agent import crm_sync, usage
        from reckon_sales_agent.agents import crm_actions, meetings
        from reckon_sales_agent.conversations.assistant import (
            deal_mover,
            journey,
            journey_records,
            journey_rules,
        )

        self.journey, self.mover, self.records, self.rules = journey, deal_mover, journey_records, journey_rules
        usage.assert_entitled = lambda company: None
        utils = self.w.frappe.utils     # the real add_days also takes a date written as text
        utils.add_days = lambda day, n: (datetime.fromisoformat(str(day)) + timedelta(days=n)).date().isoformat()
        self.calls = []
        meetings.start_meeting = lambda prospect, source, member=None: self.calls.append(("offer", prospect))
        meetings.book = lambda meeting, starts_on: self.calls.append(("book", meeting, starts_on))
        crm_actions.propose = lambda company, dt, name, action, payload, by: self.calls.append(
            ("propose", name, action, payload["stage"]))

        def sync(prospect):
            lead = self.w.add("CRM Lead", rsa_company=prospect.company, source="Reckon Sales Agent",
                              email=prospect.get("email"), mobile_no=prospect.get("phone"))["name"]
            prospect.db_set({"crm_lead": lead})
            return lead

        crm_sync.sync_to_crm = sync
        self.w.row("Sales Agent Settings", A)["create_crm_tasks"] = 1
        for name, kind, position in STATUSES:
            self.w.add("CRM Deal Status", name, type=kind, position=position)
        self.w.tables.setdefault("CRM Lead", {})
        self.w.tables.setdefault("CRM Deal", {})

    def tearDown(self):
        self.w.uninstall()

    def contact(self, name="P1", company=A, source="whatsapp", text="Hello", phone="+8801711000001", **extra):
        self.w.add("Sales Prospect", name, company=company, business_name="Rahim Traders", source_type=source,
                   phone=phone, provenance_json=json.dumps({"phone": {}} if phone else {}), review_status="Approved",
                   **extra)
        conv = self.w.add("Sales Conversation", f"C-{name}", company=company, prospect=name)["name"]
        self.say(name, text, company=company)
        return conv

    def say(self, prospect, text, company=A, name=None):
        return self.w.add("Sales Chat Message", name, company=company, conversation=f"C-{prospect}", prospect=prospect,
                          message_type="Incoming", direction="In", channel="WhatsApp", sent_at=self.w.tick(),
                          text=text, body_text=text)["name"]

    def move(self, text, prospect="P1", company=A):
        self.mover.move(company, f"C-{prospect}", self.say(prospect, text, company=company))

    def count(self, doctype):
        return len(self.w.rows(doctype))


class Rules(Base):
    def test_evidence_ignores_refusals(self):
        self.assertIn("meeting", self.rules.evidence("Can we get a demo?"))
        self.assertIn("buy", self.rules.evidence("We want to buy it. Send the invoice."))
        self.assertEqual(self.rules.evidence("We do not want a demo."), set())
        self.assertEqual(self.rules.evidence("Thanks, hello"), set())

    def test_only_one_clearly_accepted_time_is_picked(self):
        slots = [SLOT, SLOT + timedelta(days=1), SLOT.replace(hour=11)]
        self.assertEqual(self.rules.pick_slot("Tuesday 3 PM works", slots), SLOT)
        self.assertEqual(self.rules.pick_slot("ok 11:00 am", slots), SLOT.replace(hour=11))
        for text in ("3 PM works", "Is Tuesday 3 PM free?", "Not Tuesday at 3 PM", "Tuesday", "Friday 3 PM works"):
            self.assertIsNone(self.rules.pick_slot(text, slots), text)

    def test_stage_only_moves_forward_and_never_to_won(self):
        kinds = {n: {"type": t, "position": p} for n, t, p in STATUSES}
        self.assertEqual(self.rules.next_stage({"buy"}, "Qualification", kinds), "Ready to Close")
        self.assertIsNone(self.rules.next_stage({"meeting"}, "Negotiation", kinds))
        self.assertIsNone(self.rules.next_stage({"buy"}, "Won", kinds))
        self.assertIsNone(self.rules.next_stage({"buy"}, "Lost", kinds))
        self.assertNotIn("Won", self.rules.STAGE_FOR.values())


class Context(Base):
    def test_a_new_contact(self):
        out = self.journey.context(A, self.contact())
        self.assertEqual(out.stage, "new")
        self.assertIn("1 message(s)", out.summary)
        self.assertIn("published prices", out.next_step)
        self.assertNotIn("8801711000001", out.summary)
        self.assertNotIn("Rahim", out.summary)

    def test_another_company_sees_nothing(self):
        self.assertEqual(self.journey.context(B, self.contact()), self.journey.Journey())

    def test_an_old_customer_is_found_by_the_proven_number(self):
        conv = self.contact()
        lead = self.w.add("CRM Lead", rsa_company=A, mobile_no="+8801711000001")["name"]
        self.w.add("CRM Deal", rsa_company=A, lead=lead, status="Won")
        out = self.journey.context(A, conv)
        self.assertEqual(out.stage, "customer")
        self.assertIn("Bought from us before", out.summary)

    def test_the_same_number_in_another_company_is_not_them(self):
        conv = self.contact()
        lead = self.w.add("CRM Lead", rsa_company=B, mobile_no="+8801711000001")["name"]
        self.w.add("CRM Deal", rsa_company=B, lead=lead, status="Won")
        self.assertEqual(self.journey.context(A, conv).stage, "new")

    def test_a_typed_number_never_opens_someone_elses_history(self):
        conv = self.contact(source="web_chat")
        lead = self.w.add("CRM Lead", rsa_company=A, mobile_no="+8801711000001", source="Manual")["name"]
        self.w.add("CRM Deal", rsa_company=A, lead=lead, status="Won")
        self.assertEqual(self.journey.context(A, conv).stage, "new")
        self.w.row("Sales Prospect", "P1")["crm_lead"] = lead      # even when something else linked it
        self.assertEqual(self.journey.context(A, conv).stage, "new")

    def test_an_open_deal_is_carried_on(self):
        lead = self.w.add("CRM Lead", rsa_company=A, mobile_no="+8801711000001")["name"]
        conv = self.contact(crm_lead=lead)
        self.w.add("CRM Deal", rsa_company=A, lead=lead, status="Proposal/Quotation", deal_value=999999)
        out = self.journey.context(A, conv)
        self.assertEqual(out.stage, "in_deal")
        self.assertIn("Proposal/Quotation", out.summary)
        self.assertNotIn("999999", out.summary + out.next_step)

    def test_it_never_raises(self):
        self.w.frappe.db.get_value = lambda *a, **k: 1 / 0
        self.assertEqual(self.journey.context(A, "C-x"), self.journey.Journey())
        self.assertIsNone(self.journey.after_reply(A, "C-x", "m", "r"))
        self.assertTrue(self.w.errors)


class AfterReply(Base):
    def test_it_only_queues_the_work_with_ids(self):
        conv = self.contact()
        self.journey.after_reply(A, conv, "not-a-message-name", "our reply")
        method, kwargs = self.w.enqueued[-1]
        self.assertTrue(method.endswith("deal_mover.move"))
        self.assertEqual((kwargs["company"], kwargs["conversation"]), (A, conv))
        self.assertNotIn("our reply", str(kwargs))
        self.assertEqual(self.w.row("Sales Chat Message", kwargs["incoming"])["company"], A)

    def test_interest_opens_one_lead_one_deal_and_one_task(self):
        self.contact()
        self.move("I need a quotation please")
        self.move("Any news on the quotation?")
        self.assertEqual((self.count("CRM Lead"), self.count("CRM Deal"), self.count("CRM Task")), (1, 1, 1))
        deal = self.w.rows("CRM Deal")[0]
        self.assertEqual((deal["status"], deal["rsa_company"]), ("Qualification", A))
        self.assertIn(("propose", deal["name"], "set_stage", "Proposal/Quotation"), self.calls)

    def test_wanting_to_buy_never_wins_the_deal(self):
        self.contact()
        self.move("We want to buy, but give us a discount")
        deal = self.w.rows("CRM Deal")[0]
        self.assertEqual(deal["status"], "Qualification")          # the stage waits for approval
        self.assertNotIn("deal_value", deal)
        self.assertNotIn("Won", [c[-1] for c in self.calls])
        titles = sorted(t["title"].split(":")[0] for t in self.w.rows("CRM Task"))
        self.assertEqual(titles, ["Confirm the order", "Discount asked", "Follow up"])

    def test_a_demo_request_offers_times_and_an_accepted_one_is_booked(self):
        self.contact()
        self.move("Can we have a demo?")
        self.assertIn(("offer", "P1"), self.calls)
        self.w.add("Sales Meeting", "M1", company=A, prospect="P1", status="Proposed",
                   slot_options=json.dumps([str(SLOT)]))
        self.move("Tuesday 3 PM works for us")
        self.assertIn(("book", "M1", str(SLOT)), self.calls)

    def test_opted_out_people_get_nothing(self):
        self.contact(do_not_contact=1)
        self.move("How much is it?")
        self.assertEqual((self.count("CRM Lead"), self.calls), (0, []))

    def test_a_match_that_cannot_be_proven_waits_for_a_person(self):
        from reckon_sales_agent import crm_sync

        other = self.w.add("CRM Lead", rsa_company=A, mobile_no="+8801711000001", source="Manual")["name"]
        crm_sync.find_existing_lead = lambda data, company: other
        self.contact(source="web_chat")
        self.move("How much is it?")
        self.move("How much is it?")
        self.assertEqual((self.count("CRM Lead"), self.count("CRM Deal"), self.count("ToDo")), (1, 0, 1))

    def test_an_old_customer_is_linked_not_duplicated(self):
        lead = self.w.add("CRM Lead", rsa_company=A, mobile_no="+8801711000001", source="Manual")["name"]
        self.contact()
        self.move("Please send a quotation for another package")
        self.assertEqual(self.count("CRM Lead"), 1)
        self.assertEqual(self.w.row("Sales Prospect", "P1")["crm_lead"], lead)
        self.assertEqual(self.w.rows("CRM Deal")[0]["lead"], lead)

    def test_a_complaint_alone_opens_no_lead(self):
        self.contact()
        self.move("This is terrible, I want a refund")
        self.assertEqual(self.count("CRM Lead"), 0)

    def test_another_companys_message_is_ignored(self):
        self.contact()
        self.mover.move(B, "C-P1", self.say("P1", "How much?"))
        self.assertEqual(self.count("CRM Lead"), 0)


if __name__ == "__main__":
    unittest.main()
