"""Lead end-to-end check, on in-memory fakes: website widget message -> intake -> assignment -> assistant draft ->
person approves -> delivery -> CSAT.

What is real here: widget.service (tokens, limits), intake.receive_message, assignment.auto_assign, the assistant graph
(graph.run_answer with the scripted fake model), messages.queue_assistant_reply / approve_draft / deliver (policy decide, audit),
the web channel adapter's send, csat.request / csat.submit.
What is faked: the database (conv_ca1_support), the model, the queue (jobs are recorded and run by the test), the widget store.
What this does NOT prove: a real MariaDB, a real worker, Frappe's cache, a browser. The bench / sandbox checklist covers those."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_ca1_support as S  # noqa: E402

AGENT = "agent@acme.test"


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.w = S.World().standard_site().install()
        self.addCleanup(self.w.uninstall)
        self.w.unique["Sales Chat Message"] = ["external_id"]
        w = self.w
        w.rows("Conv Inbox")  # make the table exist
        w.tables["Conv Inbox"]["IN-A"].update(auto_assignment="Round robin", assistant_mode="Draft", csat_enabled=1,
                                             csat_message="How did we do?", max_open_per_agent=5)
        from reckon_sales_agent.constants import USER_ROLE
        w.roles[AGENT] = [USER_ROLE]
        w.add("User", AGENT, enabled=1)
        w.add("Tenant User Assignment", company="Acme Ltd", user=AGENT, active=1)
        w.add("Conv Inbox Member", parent="IN-A", parenttype="Conv Inbox", user=AGENT)
        w.add("Conv Agent Status", company="Acme Ltd", user=AGENT, status="Online")
        from reckon_sales_agent.conversations import intake
        self.intake = intake

        def contact(company, inbound, channel):
            name = f"P-{company}-{inbound.sender_ref}"
            if not self.w.tables.get("Sales Prospect", {}).get(name):
                self.w.add("Sales Prospect", name, company=company, business_name=inbound.sender_name or "Visitor")
            return name

        intake._contact = contact
        intake._legacy_side_effects = lambda *a, **k: None

    def test_widget_message_to_csat(self):
        w = self.w
        from conv_widget_fakes import KEY_A
        from conv_widget_fakes import World as WidgetWorld

        from reckon_sales_agent.conversations import csat, messages
        from reckon_sales_agent.conversations.assistant import graph
        from reckon_sales_agent.conversations.channels.base import get_adapter
        from reckon_sales_agent.conversations.types import InboxRef, OutboundMessage

        # 1. A visitor opens the widget and writes. The widget's receive hook is the real intake.
        widget = WidgetWorld()
        self.addCleanup(widget.close)
        widget.svc.receive = lambda company, inbound: self.intake.receive_message(
            "Acme Ltd", inbound.__class__(**{**inbound.__dict__, "inbox": "IN-A"}))
        opened = widget.open(KEY_A)
        sent = widget.send(opened["token"], "When are you open?", client_id="c0000001")
        self.assertTrue(sent)

        convs = w.rows("Sales Conversation")
        self.assertEqual(len(convs), 1)
        conv = convs[0]
        self.assertEqual((conv["company"], conv["status"], conv["inbox"]), ("Acme Ltd", "Open", "IN-A"))
        incoming = [m for m in w.rows("Sales Chat Message") if m["message_type"] == "Incoming"]
        self.assertEqual(len(incoming), 1)
        self.assertEqual(incoming[0]["company"], "Acme Ltd")

        # 2. Assignment: the one online agent got it (the real auto_assign ran inside intake).
        self.assertEqual(w.errors, [], w.errors)
        self.assertEqual(w.row("Sales Conversation", conv["name"]).get("assigned_to"), AGENT)

        # 3. The assistant was queued (not run inline); we run the job's two steps with the scripted model.
        jobs = [kw for method, kw in w.enqueued if method.endswith("assistant.usage.run_for_message")]
        self.assertEqual(len(jobs), 1)
        self.assertEqual((jobs[0]["company"], jobs[0]["conversation"]), ("Acme Ltd", conv["name"]))
        from conv_assistant_fakes import FakePorts
        ports = FakePorts(company="Acme", question="When are you open?")  # the fake knowledge base is keyed "Acme"
        answer = graph.run_answer("Acme Ltd", conv["name"], jobs[0]["message"], "trace-1", ports)
        decision = answer.decision
        self.assertIn(decision.outcome, ("draft", "handoff", "auto"))
        if decision.outcome == "handoff":
            self.skipTest("the scripted model handed over; the draft path is covered in test_conv_answer")
        outcome = messages.queue_assistant_reply("Acme Ltd", conv["name"], answer, decision)
        # Draft mode: it waits for a person; nothing is delivered yet.
        self.assertEqual(outcome.status, "Pending approval")
        self.assertEqual(w.row("Sales Chat Message", outcome.message)["delivery_status"], "Pending approval")
        self.assertFalse([m for m in w.enqueued if m[0].endswith("messages.deliver")])

        # 4. The agent approves; the message is queued, then delivered through the web adapter.
        approved = messages.approve_draft("Acme Ltd", outcome.message, AGENT)
        self.assertEqual(approved.status, "Queued")
        result = messages.deliver("Acme Ltd", outcome.message)
        self.assertTrue(result.ok)
        self.assertEqual(w.row("Sales Chat Message", outcome.message)["delivery_status"], "Sent")
        again = messages.deliver("Acme Ltd", outcome.message)  # a retry must not send twice
        self.assertTrue(again.ok)
        self.assertEqual(w.row("Sales Chat Message", outcome.message)["delivery_status"], "Sent")
        adapter = get_adapter("Website")
        self.assertTrue(adapter.send(InboxRef(company="Acme Ltd", name="IN-A", channel_type="Website"),
                                     OutboundMessage(
                                         message="m", conversation=conv["name"], text="x", attachments=(),
                                         reply_to_external_id=None)).ok)

        # 5. The agent resolves it; the survey is requested and answered once.
        w.tables["Sales Conversation"][conv["name"]].update(status="Resolved", last_inbound_at=w.clock)
        survey = csat.request("Acme Ltd", conv["name"])
        self.assertTrue(survey)
        token = next(v for k, v in w.cache.items() if k.startswith("rsa_conv_rate:"))
        self.assertTrue(csat.submit(token, 5, "Thanks!"))
        self.assertFalse(csat.submit(token, 1, "again"))  # one answer only
        self.assertEqual(w.row("Conv CSAT", survey)["rating"], 5)

        # Isolation: nothing of this flow exists under the other Company.
        for doctype in ("Sales Conversation", "Sales Chat Message", "Conv CSAT"):
            self.assertEqual([r for r in w.rows(doctype) if r.get("company") == "Other Ltd"], [], doctype)


if __name__ == "__main__":
    unittest.main()
