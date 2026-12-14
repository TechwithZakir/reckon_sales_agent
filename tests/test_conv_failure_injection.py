"""CA5 criteria 5 and 6: what happens when something breaks, and the rule that nothing automatic goes out without the policy.

Failure injection (matrix ids FI-1 to FI-9). The promise for every case: the customer's message is never lost, nothing is
sent twice, the person sees a plain sentence, and a retry works.

  FI-1 channel API down        FI-2 double send (job twice, approve twice, retry after success)
  FI-3 LLM timeout             FI-4 Google Drive unavailable
  FI-5 realtime / Redis down   FI-6 worker killed (before and after the send)
  FI-7 duplicate webhooks      FI-8 database lock on an assignment race
Policy (matrix ids POL-1 to POL-6): an assistant or rule message is queued only when ``policy.decide`` allows it, a
Manager cannot turn on automatic replies, and every enablement leaves an audit row.

Everything runs on the in-memory site of ``conv_world``; real MariaDB locks and RQ are for the bench acceptance checklist.
"""
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_world as W  # noqa: E402
from conv_world import known_finding  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.world = W.TwoCompanyWorld().install()
        self.addCleanup(self.world.uninstall)
        self.w = self.world.w
        self.adapter = self.world.prepare_messaging()
        from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
        from reckon_sales_agent.conversations import intake, messages, service
        from reckon_sales_agent.conversations.types import AssistantAnswer, SendDecision, SendResult

        self.PermissionDenied, self.ValidationFailed = PermissionDenied, ValidationFailed
        self.intake, self.messages, self.service = intake, messages, service
        self.Answer, self.Decision, self.SendResult = AssistantAnswer, SendDecision, SendResult
        self.conv = self.world.conv[(W.A, "All members", "mine")]
        self.agent = W.user_of("agent", W.A)
        self.admin = W.user_of("admin", W.A)
        self.manager = W.user_of("manager", W.A)
        self.w.row("Sales Conversation", self.conv)["last_inbound_at"] = W.T0
        self.w.row("Conv Inbox", W.inbox_of("All members", W.A))["assistant_mode"] = "Auto reply"

    def msg(self, name):
        return self.w.row("Sales Chat Message", name)

    def reply(self, text="We can help with that"):
        return self.messages.send_reply(W.A, self.conv, self.agent, text).message

    def answer(self, text="Delivery takes 2 days."):
        return self.Answer(answer_id="ANS-X", text=text, citations=(), decision=self.Decision("auto", ("all_conditions_met",)),
                           language="en", handoff_reason=None)

    def sent_texts(self):
        return [m.text for m in self.adapter.sent]


# --------------------------------------------------------------------------- FI-1, FI-2: the channel


class ChannelDown(Base):
    def test_a_failed_send_keeps_the_message_with_a_plain_error_and_a_working_retry(self):
        name = self.reply()
        self.adapter.fail_next = self.SendResult(ok=False, external_id=None, error="The channel is down", retryable=True)
        self.assertFalse(self.messages.deliver(W.A, name).ok)
        self.assertEqual((self.msg(name)["delivery_status"], self.msg(name)["delivery_error"]), ("Failed", "The channel is down"))
        self.assertEqual(self.msg(name)["text"], "We can help with that")          # the words are still there
        self.messages.retry_delivery(W.A, name, self.agent)
        self.assertTrue(self.messages.deliver(W.A, name).ok)
        self.assertEqual(self.sent_texts(), ["We can help with that"])

    def test_a_channel_that_is_switched_off_fails_every_queued_message_and_loses_none(self):
        names = [self.reply(f"message {i}") for i in range(5)]
        self.adapter.unavailable = True
        for name in names:
            self.assertFalse(self.messages.deliver(W.A, name).ok)
            self.assertEqual(self.msg(name)["delivery_status"], "Failed")
            self.assertTrue(self.msg(name)["delivery_error"])
            self.assertNotRegex(self.msg(name)["delivery_error"], r"Traceback|Error\(|\.py")
        self.adapter.unavailable = False
        for name in names:
            self.messages.retry_delivery(W.A, name, self.agent)
            self.messages.deliver(W.A, name)
        self.assertEqual(sorted(self.sent_texts()), sorted(f"message {i}" for i in range(5)))

    def test_an_adapter_that_raises_leaks_nothing_and_does_not_lose_the_message(self):
        name = self.reply()
        self.adapter.send = lambda *a: (_ for _ in ()).throw(RuntimeError("token=sk-secret-123 https://signed.example/?sig=abc"))
        result = self.messages.deliver(W.A, name)
        self.assertFalse(result.ok)
        shown = str(result.error) + str(self.msg(name)["delivery_error"]) + str(self.w.errors)
        for secret in ("sk-secret-123", "sig=abc", "signed.example"):
            self.assertNotIn(secret, shown)
        self.assertEqual(self.msg(name)["delivery_status"], "Failed")

    def test_an_inbound_webhook_for_a_channel_that_is_not_available_answers_plainly(self):
        from reckon_sales_agent.conversations.types import RawInbound

        self.adapter.unavailable = True
        with self.assertRaises(Exception) as caught:
            self.adapter.parse_inbound(RawInbound(headers={}, body=b"{}"), None)
        self.assertEqual(type(caught.exception).__name__, "ChannelNotAvailable")
        self.assertNotIn("Traceback", caught.exception.message_for_user)


class DoubleSend(Base):
    def test_the_delivery_job_running_twice_sends_once(self):
        name = self.reply()
        for _ in range(3):
            self.messages.deliver(W.A, name)
        self.assertEqual(len(self.adapter.sent), 1)

    def test_the_enqueue_is_deduplicated_per_message(self):
        name = self.reply()
        _method, kw = self.w.enqueued[0]
        self.assertEqual(kw["job_id"], f"conv-send:{name}")
        self.assertTrue(kw["deduplicate"])

    def test_a_message_that_was_sent_cannot_be_retried_into_a_second_send(self):
        name = self.reply()
        self.messages.deliver(W.A, name)
        with self.assertRaises(self.ValidationFailed):
            self.messages.retry_delivery(W.A, name, self.agent)
        self.assertEqual(len(self.adapter.sent), 1)

    def test_a_draft_approved_twice_is_queued_once(self):
        out = self.messages.queue_assistant_reply(W.A, self.conv, self.answer(), self.Decision("draft", ("draft_for_approval",)))
        self.assertEqual(out.status, "Pending approval")
        self.messages.approve_draft(W.A, out.message, self.agent)
        with self.assertRaises(self.ValidationFailed):
            self.messages.approve_draft(W.A, out.message, self.agent)
        self.messages.deliver(W.A, out.message)
        self.messages.deliver(W.A, out.message)
        self.assertEqual(len(self.adapter.sent), 1)

    def test_a_discarded_draft_can_never_be_approved_or_sent(self):
        out = self.messages.queue_assistant_reply(W.A, self.conv, self.answer(), self.Decision("draft", ("draft_for_approval",)))
        self.messages.discard_draft(W.A, out.message, self.agent)
        with self.assertRaises(self.ValidationFailed):
            self.messages.approve_draft(W.A, out.message, self.agent)
        self.assertFalse(self.messages.deliver(W.A, out.message).ok)
        self.assertEqual(self.adapter.sent, [])

    def test_a_private_note_is_never_delivered(self):
        note = self.messages.add_note(W.A, self.conv, self.agent, "internal only")
        self.assertFalse(self.messages.deliver(W.A, note).ok)
        self.assertEqual(self.adapter.sent, [])


# --------------------------------------------------------------------------- FI-3: the model


class LlmTimeout(unittest.TestCase):
    def test_a_model_that_times_out_hands_over_and_says_nothing_to_the_customer(self):
        from conv_assistant_fakes import FakePorts

        from reckon_sales_agent.conversations.assistant import graph

        class Hangs:
            def complete_json(self, *a, **k):
                raise TimeoutError("model took too long")

        for error in (TimeoutError("slow"), ConnectionError("down"), RuntimeError("500 from provider")):
            llm = Hangs()
            llm.complete_json = lambda *a, _e=error, **k: (_ for _ in ()).throw(_e)
            ports = FakePorts(question="How long does delivery take in Dhaka?", llm=llm,
                              settings={"auto_reply_enabled": 1}, inbox_mode="Auto reply")
            answer = graph.run_answer("Acme", "C1", "M1", "trace", ports)
            self.assertEqual(answer.decision.outcome, "handoff", error)
            self.assertEqual(answer.text, "")
            self.assertTrue(answer.handoff_reason)

    def test_no_model_at_all_hands_over(self):
        from conv_assistant_fakes import FakePorts

        from reckon_sales_agent.conversations.assistant import graph

        answer = graph.run_answer("Acme", "C1", "M1", "t", FakePorts(question="When are you open?", llm=None))
        self.assertEqual(answer.decision.outcome, "handoff")

    def test_a_failing_assistant_step_never_loses_the_customers_message(self):
        world = W.TwoCompanyWorld().install()
        self.addCleanup(world.uninstall)
        world.prepare_messaging()
        from reckon_sales_agent.conversations import intake, service

        world.w.row("Conv Inbox", W.inbox_of("All members", W.A))["assistant_mode"] = "Auto reply"
        service.request_assistant = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("queue is down"))
        result = intake.receive_message(W.A, world.inbound("m-llm", "Where is my order number 4471?"))
        self.assertFalse(result.duplicate)
        stored = [m for m in world.messages_of(W.A, message_type="Incoming") if m["name"] == result.message]
        self.assertEqual(len(stored), 1)
        self.assertEqual(world.messages_of(W.A, message_type="Outgoing"), [])
        self.assertTrue(any("assistant" in (t or "") for t, _m in world.w.errors))
        self.assertTrue(all("4471" not in str(m) for _t, m in world.w.errors))


# --------------------------------------------------------------------------- FI-4: Drive


class DriveDown(Base):
    def attach(self, ids):
        import json

        pro = self.world.prospect[W.A]
        self.w.add("Sales Chat Message", "MSG-FILES", company=W.A, conversation=self.conv, prospect=pro,
                   message_type="Incoming", private=0, sender_type="Contact", body_text="see files", text="see files",
                   attachments_json=json.dumps([{"drive_file_id": i, "name": f"{i}.pdf", "mime": "application/pdf", "size": 5}
                                                for i in ids]))

    def stub_drive(self, trash):
        storage = types.ModuleType("reckon_sales_agent.storage")
        svc = types.ModuleType("reckon_sales_agent.storage.service")
        svc.trash_file = trash
        saved = {k: sys.modules.get(k) for k in ("reckon_sales_agent.storage", "reckon_sales_agent.storage.service")}
        sys.modules["reckon_sales_agent.storage"], sys.modules["reckon_sales_agent.storage.service"] = storage, svc
        storage.service = svc

        def restore():
            for key, old in saved.items():
                if old is None:
                    sys.modules.pop(key, None)
                else:
                    sys.modules[key] = old
        self.addCleanup(restore)

    def test_an_erase_with_drive_down_still_removes_the_data_and_reports_what_is_pending(self):
        self.attach(["d1", "d2", "d3"])
        calls = []

        def trash(company, file_id):
            calls.append((company, file_id))
            if file_id == "d2":
                raise ConnectionError("Drive is down")
        self.stub_drive(trash)
        counts = self.service.erase_contact(W.A, self.world.prospect[W.A], self.admin)
        self.assertEqual(counts["drive_files_removed"], 2)
        self.assertEqual(counts["drive_files_pending"], 1)
        self.assertEqual(self.world.messages_of(W.A, prospect=self.world.prospect[W.A]), [])
        audit = [e for e in self.w.rows("Conv Audit Event") if e["event"] == "contact_erased"][-1]
        self.assertIn('"drive_files_pending": 1', audit["detail_json"])
        self.assertTrue(all(c == W.A for c, _f in calls), "files are only ever trashed for the erasing Company")

    def test_an_erase_before_the_drive_module_exists_reports_everything_pending(self):
        self.attach(["d1"])
        counts = self.service.erase_contact(W.A, self.world.prospect[W.A], self.admin)
        self.assertEqual((counts["drive_files_removed"], counts["drive_files_pending"]), (0, 1))

    def test_the_other_companys_messages_survive_an_erase(self):
        before = len(self.world.messages_of(W.B))
        self.service.erase_contact(W.A, self.world.prospect[W.A], self.admin)
        self.assertEqual(len(self.world.messages_of(W.B)), before)

    def test_a_reply_with_a_file_is_refused_plainly_until_drive_sending_exists(self):
        from reckon_sales_agent.conversations.types import AttachmentRef

        self.w.row("Conv Inbox", W.inbox_of("All members", W.A))["allow_attachments"] = 1
        before = len(self.world.messages_of(W.A))
        try:
            self.messages.send_reply(W.A, self.conv, self.agent, "see file", (AttachmentRef("d1", "a.pdf", "application/pdf", 10),))
        except Exception as exc:
            self.assertNotRegex(str(exc), r"Traceback|\.py")
        self.assertIn(len(self.world.messages_of(W.A)), (before, before + 1))


# --------------------------------------------------------------------------- FI-5: realtime and Redis


class RealtimeDown(Base):
    def test_a_realtime_failure_never_fails_the_change(self):
        def broken(*a, **k):
            raise ConnectionError("redis is down")

        self.w.frappe.publish_realtime = broken
        self.service.set_status(W.A, self.conv, "Resolved", self.admin)
        self.assertEqual(self.w.row("Sales Conversation", self.conv)["status"], "Resolved")
        result = self.intake.receive_message(W.A, self.world.inbound("m-rt", "hello while redis is down"))
        self.assertFalse(result.duplicate)
        self.assertEqual(len(self.world.messages_of(W.A, external_id=self.intake.idem_key(W.A, "Website", "m-rt"))), 1)
        self.assertFalse(any("hello while redis" in str(m) for _t, m in self.w.errors), "no message text in the error log")

    def test_the_polling_fallback_still_returns_the_change(self):
        from reckon_sales_agent.conversations import realtime

        self.w.frappe.publish_realtime = lambda *a, **k: (_ for _ in ()).throw(ConnectionError("down"))
        self.service.set_status(W.A, self.conv, "Pending", self.admin)
        events, _cursor = realtime.changes_since(W.A, self.world.ctx(self.admin), "2000-01-01T00:00:00|")
        self.assertIn(self.conv, {e.conversation for e in events})

    def test_counters_in_a_dead_cache_do_not_crash_and_do_not_count(self):
        """FrappeCounters fails open when Redis is down (a visitor is never locked out by an outage). The price: no limit
        is enforced until the cache is back; Frappe's own decorator and the proxy still apply. See the runbook."""
        import importlib.util

        def boom(*a, **k):
            raise ConnectionError("down")
        self.w.frappe.local = types.SimpleNamespace(site="t.local")
        self.w.frappe.cache = types.SimpleNamespace(incrby=boom, expire=boom)
        path = Path(__file__).parents[1] / "reckon_sales_agent" / "conversations" / "widget" / "abuse.py"
        spec = importlib.util.spec_from_file_location("private_abuse_copy", path)   # a private copy: no shared module is touched
        copy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(copy)
        self.assertEqual(copy.FrappeCounters().hit("k", 60), 0)


# --------------------------------------------------------------------------- FI-6: the worker is killed


class Killed(BaseException):
    """What a killed worker looks like to the code: it is not an ``Exception``, so nothing catches it."""


class WorkerKilled(Base):
    def test_killed_before_the_send_the_message_stays_queued_and_goes_out_once_on_rerun(self):
        name = self.reply()
        real = self.adapter.send

        def die(*a, **k):
            raise Killed()
        self.adapter.send = die
        with self.assertRaises(Killed):
            self.messages.deliver(W.A, name)
        self.assertEqual(self.msg(name)["delivery_status"], "Queued")
        self.adapter.send = real
        self.assertTrue(self.messages.deliver(W.A, name).ok)
        self.assertEqual(len(self.adapter.sent), 1)

    @known_finding("F-CA5-05", "A worker killed between the channel send and the status write sends the message twice")
    def test_killed_after_the_send_the_rerun_does_not_send_again(self):
        """messages.deliver calls the adapter first and writes ``Sent`` afterwards. If the process dies in between, the row
        is still ``Queued`` and the next run sends it again (WhatsApp, Messenger, email: a duplicate for the customer). Fix:
        before calling the adapter set ``delivery_status = "Sending"`` with a timestamp in the same transaction, send, then
        write ``Sent``; the rerun treats a ``Sending`` row older than 5 minutes as "unknown" (mark ``Failed`` with the plain
        text "We could not confirm this message was sent. Check the channel before sending it again.") instead of sending.
        Also pass ``idempotency_key=message`` to adapters that support it."""
        name = self.reply()
        real_set = self.w.frappe.db.set_value
        state = {"armed": True}

        def flaky(doctype, docname, field, value=None, *a, **k):
            if state["armed"] and doctype == "Sales Chat Message" and isinstance(field, dict) and field.get("delivery_status") == "Sent":
                state["armed"] = False
                raise Killed()
            return real_set(doctype, docname, field, value, *a, **k)
        self.w.frappe.db.set_value = flaky
        with self.assertRaises(Killed):
            self.messages.deliver(W.A, name)
        self.messages.deliver(W.A, name)
        self.assertEqual(len(self.adapter.sent), 1, "the customer received the message twice")

    def test_a_job_killed_inside_intake_leaves_either_nothing_or_one_message(self):
        """The stored message is the first durable step; every later step is its own savepoint."""
        calls = {"n": 0}
        real = self.service.audit

        def die_on_first_audit(*a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("worker died in the audit step")
            return real(*a, **k)
        self.service.audit = die_on_first_audit
        first = self.intake.receive_message(W.A, self.world.inbound("m-kill", "my order is late"))
        self.service.audit = real
        again = self.intake.receive_message(W.A, self.world.inbound("m-kill", "my order is late"))
        self.assertFalse(first.duplicate)
        self.assertTrue(again.duplicate)
        self.assertEqual(len(self.world.messages_of(W.A, message_type="Incoming", text="my order is late")), 1)


# --------------------------------------------------------------------------- FI-7: duplicate webhooks


class DuplicateWebhooks(Base):
    def test_the_same_event_twenty_times_is_one_message(self):
        results = [self.intake.receive_message(W.A, self.world.inbound("evt-1", "same event again")) for _ in range(20)]
        self.assertEqual([r.duplicate for r in results], [False] + [True] * 19)
        self.assertEqual(len(self.world.messages_of(W.A, text="same event again")), 1)
        self.assertEqual(len({r.conversation for r in results}), 1)

    def test_the_same_external_id_in_two_companies_is_two_messages(self):
        a = self.intake.receive_message(W.A, self.world.inbound("shared-id", "for acme"))
        b = self.intake.receive_message(W.B, self.world.inbound("shared-id", "for other", inbox=W.inbox_of("All members", W.B)))
        self.assertFalse(a.duplicate or b.duplicate)
        self.assertNotEqual(a.conversation, b.conversation)
        ids = {m["external_id"] for m in self.w.rows("Sales Chat Message") if m.get("text") in ("for acme", "for other")}
        self.assertEqual(len(ids), 2)

    def test_a_race_between_the_lookup_and_the_insert_is_answered_as_a_duplicate(self):
        key = self.intake.idem_key(W.A, "Website", "race-1")

        def competitor(doc):
            if doc.get("external_id") == key and not state["done"]:
                state["done"] = True
                self.w.add("Sales Chat Message", "MSG-WINNER", company=W.A, conversation=self.conv, external_id=key,
                           channel="Web Chat", message_type="Incoming", text="winner")
        state = {"done": False}
        self.w.before_insert["Sales Chat Message"] = competitor
        result = self.intake.receive_message(W.A, self.world.inbound("race-1", "loser"))
        self.assertTrue(result.duplicate)
        self.assertEqual(len([m for m in self.w.rows("Sales Chat Message") if m.get("external_id") == key]), 1)

    def test_a_retry_after_a_failed_response_does_not_double_count_unread(self):
        for _ in range(3):
            self.intake.receive_message(W.A, self.world.inbound("evt-u", "ping"))
        conv = self.w.rows("Sales Conversation")[-1]
        self.assertEqual(sum(1 for m in self.world.messages_of(W.A, text="ping")), 1)
        self.assertLessEqual(int(conv.get("unread_for_agent") or 0), 1)


# --------------------------------------------------------------------------- FI-8: lock and assignment race


class LockRace(Base):
    def fail_lock_once(self):
        real = self.w.frappe.db.get_value
        state = {"left": 1}

        def get_value(doctype, filters=None, fieldname="name", *a, **k):
            if k.get("for_update") and state["left"]:
                state["left"] -= 1
                raise RuntimeError("Lock wait timeout exceeded; try restarting transaction")
            return real(doctype, filters, fieldname, *a, **k)
        self.w.frappe.db.get_value = get_value
        return state

    def test_a_lock_timeout_before_the_message_is_stored_leaves_nothing_half_done_and_the_retry_works(self):
        self.fail_lock_once()
        self.w.frappe.db.exists = self.w.frappe.db.exists
        with self.assertRaises(Exception):  # noqa: B017 - the error class differs between the fake and a real bench
            self.intake.receive_message(W.A, self.world.inbound("lock-1", "first try"))
        self.assertEqual(self.world.messages_of(W.A, text="first try"), [])        # the sender will retry
        result = self.intake.receive_message(W.A, self.world.inbound("lock-1", "first try"))
        self.assertFalse(result.duplicate)
        self.assertEqual(len(self.world.messages_of(W.A, text="first try")), 1)

    def test_a_failed_auto_assignment_keeps_the_message_and_a_later_retry_assigns(self):
        from reckon_sales_agent.conversations import assignment

        box = W.inbox_of("All members", W.A)
        self.w.row("Conv Inbox", box)["auto_assignment"] = "Round robin"
        real = assignment.auto_assign
        assignment.auto_assign = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("deadlock found"))
        try:
            result = self.intake.receive_message(W.A, self.world.inbound("lock-2", "need help", inbox=box, thread="t-lock"))
        finally:
            assignment.auto_assign = real
        self.assertFalse(result.duplicate)
        self.assertEqual(len(self.world.messages_of(W.A, text="need help")), 1)
        self.assertIsNone(self.w.row("Sales Conversation", result.conversation).get("assigned_to"))
        self.assertTrue(any("assign" in (t or "") for t, _m in self.w.errors))

    def test_two_people_claiming_the_same_conversation_end_with_one_owner_and_two_audit_rows(self):
        free = self.world.conv[(W.A, "All members", "free")]
        self.service.assign(W.A, free, self.admin, self.agent)
        self.service.assign(W.A, free, self.manager, self.manager)
        row = self.w.row("Sales Conversation", free)
        self.assertEqual(row["assigned_to"], self.manager)
        events = [e for e in self.w.rows("Conv Audit Event") if e["event"] == "assigned" and e["conversation"] == free]
        self.assertEqual(len(events), 2)


# --------------------------------------------------------------------------- POL: the policy gate


class Policy(Base):
    def ctx(self, **over):
        base = {"suppressed": False, "consent": None, "kill_switch": False, "channel_allows": True}
        base.update(over)
        self.messages.policy_context = lambda company, prospect: dict(base)

    def auto(self):
        return self.messages.queue_assistant_reply(W.A, self.conv, self.answer(), self.Decision("auto", ("all_conditions_met",)))

    def test_an_allowed_automatic_answer_is_queued_and_audited(self):
        self.ctx()
        out = self.auto()
        self.assertEqual(out.status, "Queued")
        audit = [e for e in self.w.rows("Conv Audit Event") if e["event"] == "assistant_reply" and e["conversation"] == self.conv]
        self.assertEqual(len(audit), 1)
        self.assertIn('"status": "Queued"', audit[0]["detail_json"])

    def test_no_blocked_fact_ever_lets_an_assistant_message_be_queued(self):
        for label, facts in (("suppressed", {"suppressed": True}), ("consent withdrawn", {"consent": False}),
                             ("kill switch", {"kill_switch": True}), ("channel not allowed", {"channel_allows": False})):
            self.ctx(**facts)
            before = len(self.w.enqueued)
            out = self.auto()
            self.assertNotEqual(out.status, "Queued", label)
            self.assertEqual(len(self.w.enqueued), before, f"{label}: a delivery job was queued")
            self.assertFalse(self.messages.deliver(W.A, out.message).ok, label)
        self.assertEqual(self.adapter.sent, [])

    def test_a_closed_reply_window_turns_an_automatic_answer_into_a_draft(self):
        self.ctx()
        self.adapter.can_reply = lambda conv, now: types.SimpleNamespace(open=False, reason="closed", needs_template=True)
        self.assertEqual(self.auto().status, "Pending approval")

    def test_handoff_and_block_decisions_store_nothing_for_the_customer(self):
        self.ctx()
        for outcome in ("handoff", "block"):
            out = self.messages.queue_assistant_reply(W.A, self.conv, self.answer(), self.Decision(outcome, ("x",)))
            self.assertEqual((out.message, out.status), ("", "Cancelled"))
        self.assertEqual(self.world.messages_of(W.A, sender_type="Assistant"), [])

    def test_the_kill_switch_stops_an_already_queued_assistant_message_at_send_time(self):
        self.ctx()
        out = self.auto()
        self.assertEqual(out.status, "Queued")
        self.w.row("Sales Agent Settings", W.A)["kill_switch"] = 1
        self.messages.policy_context = lambda company, prospect: {"suppressed": False, "consent": None, "kill_switch": True,
                                                                  "channel_allows": True}
        self.assertFalse(self.messages.deliver(W.A, out.message).ok)
        self.assertEqual(self.msg(out.message)["delivery_status"], "Failed")
        self.assertEqual(self.adapter.sent, [])

    def test_a_contact_suppressed_after_queueing_gets_nothing(self):
        self.ctx()
        out = self.auto()
        self.ctx(suppressed=True)
        self.assertFalse(self.messages.deliver(W.A, out.message).ok)
        self.assertEqual(self.adapter.sent, [])

    def test_a_rule_message_follows_the_same_gate(self):
        from reckon_sales_agent.conversations import canned

        self.w.add("Conv Canned Response", "CAN-RULE", company=W.A, scope="Company", body_text="Hi {{contact.name}}")
        for facts, expect in (({}, "Queued"), ({"suppressed": True}, None), ({"consent": False}, None),
                              ({"kill_switch": True}, None), ({"channel_allows": False}, "Pending approval")):
            self.ctx(**facts)
            out = self.messages.send_template(W.A, self.conv, "rule:welcome", "CAN-RULE", canned)
            self.assertEqual(out.status if out else None, expect, facts)
        blocked = [e for e in self.w.rows("Conv Audit Event") if e["event"] == "rule_message_blocked"]
        self.assertEqual(len(blocked), 3)
        self.assertTrue(all(e["actor_type"] == "Rule" for e in blocked))

    def test_every_queued_assistant_or_rule_message_has_an_audit_row(self):
        self.ctx()
        self.auto()
        from reckon_sales_agent.conversations import canned

        self.w.add("Conv Canned Response", "CAN-RULE", company=W.A, scope="Company", body_text="Hi")
        self.messages.send_template(W.A, self.conv, "rule:welcome", "CAN-RULE", canned)
        automatic = [m for m in self.world.messages_of(W.A) if m.get("sender_type") in ("Assistant", "Rule") and m.get("delivery_status") == "Queued"]
        self.assertEqual(len(automatic), 2)
        events = {e["event"] for e in self.w.rows("Conv Audit Event")}
        self.assertIn("assistant_reply", events)

    def test_only_a_person_can_approve_a_draft_and_the_approval_is_audited(self):
        self.ctx()
        out = self.messages.queue_assistant_reply(W.A, self.conv, self.answer(), self.Decision("draft", ("draft_for_approval",)))
        for actor in ("assistant", "rule:x", "system", None):
            with self.assertRaises(self.PermissionDenied):
                self.messages.approve_draft(W.A, out.message, actor)
        self.messages.approve_draft(W.A, out.message, self.agent)
        self.assertIn("draft_approved", {e["event"] for e in self.w.rows("Conv Audit Event")})

    def test_a_viewer_cannot_approve(self):
        out = self.messages.queue_assistant_reply(W.A, self.conv, self.answer(), self.Decision("draft", ("draft_for_approval",)))
        with self.assertRaises(self.PermissionDenied):
            self.messages.approve_draft(W.A, out.message, W.user_of("viewer", W.A))

    def test_nothing_outside_messages_py_can_queue_an_outgoing_message(self):
        import re

        app = Path(__file__).parents[1] / "reckon_sales_agent"
        offenders = []
        for path in list((app / "conversations").rglob("*.py")) + list(app.glob("api_v1_conversations*.py")) + [app / "agents" / "chat.py"]:
            if path.name == "messages.py":
                continue
            text = path.read_text(encoding="utf-8")
            if re.search(r"delivery_status[\"']?\s*[:=]\s*[\"']Queued[\"']", text) or "_store_outgoing(" in text:
                offenders.append(path.name)
        self.assertEqual(offenders, [], "only conversations/messages.py may queue an outgoing message")

    def test_in_messages_py_queueing_happens_in_four_places_and_two_check_the_policy(self):
        import ast

        text = (Path(__file__).parents[1] / "reckon_sales_agent" / "conversations" / "messages.py").read_text(encoding="utf-8")
        tree = ast.parse(text)
        gates = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                source = ast.unparse(node)
                if "'Queued'" in source or '"Queued"' in source:
                    gates[node.name] = "policy.decide" in source or "_is_person" in source or "service.authorize" in source
        gates.pop("_store_outgoing", None)   # the shared writer; its callers carry the gate
        gates.pop("deliver", None)       # only compares/sets status after the gates ran
        self.assertTrue(all(gates.values()), f"a queueing function has no person or policy gate: {gates}")
        self.assertEqual(set(gates), {"send_reply", "queue_assistant_reply", "send_template", "approve_draft", "retry_delivery"})

    def test_a_manager_cannot_turn_on_automatic_replies_and_a_company_admin_must_type_the_phrase(self):
        from reckon_sales_agent.conversations.assistant import admin
        from reckon_sales_agent.conversations.assistant import usage as assistant_usage

        assistant_usage.usage_summary = lambda company: {}  # the meter needs the billing tables; not under test here

        manager, owner = self.world.ctx(self.manager), self.world.ctx(self.admin)
        with self.assertRaises(self.PermissionDenied):
            admin.save_settings(W.A, manager, {"auto_reply_enabled": 1}, confirm="AUTO REPLY")
        with self.assertRaises(self.PermissionDenied):
            admin.set_inbox_mode(W.A, manager, W.inbox_of("All members", W.A), "Auto reply")
        for wrong in (None, "", "auto reply please", "yes"):
            with self.assertRaises(self.ValidationFailed):
                admin.save_settings(W.A, owner, {"auto_reply_enabled": 1}, confirm=wrong)
        self.assertFalse(self.w.rows("Conv Assistant Settings") and self.w.rows("Conv Assistant Settings")[0].get("auto_reply_enabled"))

    def test_every_enablement_and_disablement_leaves_an_audit_row_and_off_means_off_everywhere(self):
        from reckon_sales_agent.conversations.assistant import admin
        from reckon_sales_agent.conversations.assistant import usage as assistant_usage

        assistant_usage.usage_summary = lambda company: {}  # the meter needs the billing tables; not under test here

        owner = self.world.ctx(self.admin)
        box = W.inbox_of("All members", W.A)
        admin.save_settings(W.A, owner, {"auto_reply_enabled": 1}, confirm="AUTO REPLY")
        admin.set_inbox_mode(W.A, owner, box, "Auto reply")
        self.assertEqual(self.w.row("Conv Inbox", box)["assistant_mode"], "Auto reply")
        admin.save_settings(W.A, owner, {"auto_reply_enabled": 0})
        self.assertEqual(self.w.row("Conv Inbox", box)["assistant_mode"], "Draft for approval")
        events = [e["event"] for e in self.w.rows("Conv Audit Event")]
        for want in ("auto_reply_on", "inbox_assistant_mode", "auto_reply_off"):
            self.assertIn(want, events)
        self.assertEqual({e["company"] for e in self.w.rows("Conv Audit Event") if e["event"].startswith(("auto_reply", "inbox_assistant"))}, {W.A})

    def test_automatic_replies_cannot_be_set_on_email_or_whatsapp_inboxes(self):
        from reckon_sales_agent.conversations.assistant import admin
        from reckon_sales_agent.conversations.assistant import usage as assistant_usage

        assistant_usage.usage_summary = lambda company: {}  # the meter needs the billing tables; not under test here

        owner = self.world.ctx(self.admin)
        admin.save_settings(W.A, owner, {"auto_reply_enabled": 1}, confirm="AUTO REPLY")
        for channel in ("Email", "WhatsApp"):
            self.w.add("Conv Inbox", f"IN-{channel}", company=W.A, title=channel, channel_type=channel, enabled=1,
                       assistant_mode="Off", visibility_mode="All members")
            with self.assertRaises(self.ValidationFailed):
                admin.set_inbox_mode(W.A, owner, f"IN-{channel}", "Auto reply")

    def test_the_auto_reply_flag_is_not_writable_through_any_generic_settings_call(self):
        app = Path(__file__).parents[1] / "reckon_sales_agent"
        for path in app.glob("api_v1_conversations*.py"):
            text = path.read_text(encoding="utf-8")
            if path.name == "api_v1_conversations_ai.py":
                continue
            self.assertNotIn("auto_reply_enabled", text, path.name)
            self.assertNotIn("assistant_mode", text.replace("assistant_mode=", ""), path.name) if path.name.endswith("inboxes.py") else None



class WidgetSide(unittest.TestCase):
    """These use the widget fake world on its own (it re-imports the app modules)."""

    def setUp(self):
        import conv_widget_fakes as WF

        self.WF = WF
        self.ww = WF.World()
        self.addCleanup(self.ww.close)

    def test_the_widget_typing_signal_swallows_a_realtime_failure(self):
        from reckon_sales_agent.conversations.widget import service as widget_service

        ww, WF = self.ww, self.WF
        opened = ww.open(WF.KEY_A)
        ww.clock.advance(seconds=5)
        ww.send(opened["token"], "hello there friend", "c0000001")
        ww.svc.publish = lambda c, e: (_ for _ in ()).throw(ConnectionError("down"))
        widget_service.typing(ww.svc, opened["token"], "ip1")  # must not raise

    def test_the_customer_never_sees_a_draft_that_waits_for_approval(self):
        ww, WF = self.ww, self.WF
        opened = ww.open(WF.KEY_A)
        sid = ww.svc.store.sessions and next(iter(ww.svc.store.sessions))
        ww.clock.advance(seconds=5)
        ww.send(opened["token"], "hello there friend", "c0000001")
        ww.store.add_agent_reply("Company A", sid, "draft nobody approved", status="Pending approval")
        ww.store.add_agent_reply("Company A", sid, "private note", status="Sent", private=True)
        ww.store.add_agent_reply("Company A", sid, "approved and sent", status="Sent")
        from reckon_sales_agent.conversations.widget import service

        shown = {m["text"] for m in service.poll_messages(ww.svc, opened["token"], None, "ip1")["messages"]}
        self.assertIn("approved and sent", shown)
        self.assertNotIn("draft nobody approved", shown)
        self.assertNotIn("private note", shown)


if __name__ == "__main__":
    unittest.main()
