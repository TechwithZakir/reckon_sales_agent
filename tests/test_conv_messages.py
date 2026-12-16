"""CA1: replies, private notes, drafts, delivery and HTML cleaning, on an in-memory site with a fake channel adapter."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_fakes as F  # noqa: E402
from test_conv_service import CO  # noqa: E402
from test_conv_service import Base as ServiceBase  # noqa: E402

NOW = datetime(2026, 12, 14, 9, 0)


class Pure(unittest.TestCase):
    def test_clean_text(self):
        from reckon_sales_agent.conversations import messages as M
        self.assertEqual(M.clean_text("  a\x00b\r\nc\x07  "), "ab\nc")
        self.assertEqual(len(M.clean_text("x" * 20000)), M.MAX_TEXT)
        self.assertEqual(M.clean_text(None), "")

    def test_preview(self):
        from reckon_sales_agent.conversations import messages as M
        self.assertEqual(M.preview_text("<b>Hi</b>\n  there &amp; you"), "Hi there & you")
        self.assertEqual(len(M.preview_text("word " * 100)), 140)
        self.assertTrue(M.preview_text("word " * 100).endswith("…"))

    def test_sanitise_html(self):
        from reckon_sales_agent.conversations import messages as M
        dirty = ('<p onclick="x()">Hi <b>there</b></p><script>alert(1)</script><img src=x onerror=alert(1)>'
                 '<a href="javascript:alert(1)">bad</a><a href="https://ok.example/p?q=1" target="_blank">ok</a>'
                 '<iframe src="https://evil"></iframe><style>*{}</style>')
        clean = M.sanitise_html(dirty)
        for bad in ("<script", "onclick", "onerror", "javascript:", "<img", "<iframe", "<style", "alert"):
            self.assertNotIn(bad, clean)
        self.assertIn("<b>there</b>", clean)
        self.assertIn("https://ok.example/p?q=1", clean)

    def test_attachment_checks(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        from reckon_sales_agent.conversations import messages as M
        from reckon_sales_agent.conversations.types import AttachmentRef
        ok = AttachmentRef("d1", "a.pdf", "application/pdf", 100)
        M.check_attachments((), False)
        M.check_attachments((ok,), True)
        for items, allowed in (((ok,), False), ((AttachmentRef("", "a", "x", 5),), True),
                               ((AttachmentRef("d", "a", "x", 0),), True),
                               ((AttachmentRef("d", "a", "x", 10**9),), True),
                               ((AttachmentRef("d", "a", "x", 5, "Blocked"),), True),
                               ((ok,) * (M.MAX_ATTACHMENTS + 1), True)):
            with self.assertRaises(ValidationFailed):
                M.check_attachments(items, allowed)


class Base(ServiceBase):
    def setUp(self):
        super().setUp()
        from reckon_sales_agent.conversations import messages
        self.messages = messages
        self.adapter = F.FakeChannelAdapter("Website")
        messages._adapter = lambda channel_type: self.adapter
        self.w.add("Sales Prospect", "P1", company=CO, business_name="Visitor", email=None, phone=None)
        self.c = self.conv(assigned="ag@x.com", last_inbound_at=NOW, waiting_since=NOW, ai_mode="Company default")
        self.w.row("Conv Inbox", "IN-A")["allow_attachments"] = 0

    def msg(self, name):
        return self.w.row("Sales Chat Message", name)

    def all_msgs(self, **kw):
        return [m for m in self.w.rows("Sales Chat Message") if all(m.get(k) == v for k, v in kw.items())]


class Notes(Base):
    def test_note_is_private_never_queued_and_keeps_the_preview(self):
        name = self.messages.add_note(CO, self.c, "ag@x.com", "customer is difficult", ("man@x.com", "out@x.com", "ghost@x.com"))
        n = self.msg(name)
        self.assertEqual((n["private"], n["message_type"], n["delivery_status"]), (1, "Note", None))
        self.assertEqual(n["mentions_json"], '["man@x.com"]')  # only people of this Company
        self.assertEqual(self.w.enqueued, [])
        self.assertEqual(self.w.row("Sales Conversation", self.c)["last_message_preview"], "preview 1")
        self.assertIn("note_added", [e["event"] for e in self.w.rows("Conv Audit Event")])
        self.assertEqual(self.adapter.sent, [])

    def test_note_by_administrator_shows_that_person_not_system(self):
        """erpdev: a note by Administrator (no "@") was stored as a System note and showed "System" as its author."""
        n = self.msg(self.messages.add_note(CO, self.c, "Administrator", "x"))
        self.assertEqual((n["sender_type"], n["sender_user"]), ("Agent", "Administrator"))
        n = self.msg(self.messages.add_note(CO, self.c, "ag@x.com", "x"))
        self.assertEqual((n["sender_type"], n["sender_user"]), ("Agent", "ag@x.com"))

    def test_a_note_cannot_be_delivered_even_if_asked(self):
        name = self.messages.add_note(CO, self.c, "ag@x.com", "internal")
        result = self.messages.deliver(CO, name)
        self.assertFalse(result.ok)
        self.assertEqual(self.adapter.sent, [])

    def test_viewer_and_outsider_cannot_write_notes(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        for user in ("view@x.com", "out@x.com"):
            with self.assertRaises(PermissionDenied):
                self.messages.add_note(CO, self.c, user, "hi")
        self.assertEqual(self.all_msgs(message_type="Note"), [])

    def test_empty_note_refused(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        with self.assertRaises(ValidationFailed):
            self.messages.add_note(CO, self.c, "ag@x.com", "  \x00 ")

    def test_activity_lines_do_not_move_the_list(self):
        before = self.w.row("Sales Conversation", self.c)["last_activity_at"]
        self.messages.add_activity(CO, self.c, "Assigned to Ag", "ag@x.com")
        self.assertEqual(self.w.row("Sales Conversation", self.c)["last_activity_at"], before)


class Replies(Base):
    def test_reply_is_stored_queued_and_enqueued_once(self):
        out = self.messages.send_reply(CO, self.c, "ag@x.com", "Happy to help")
        self.assertEqual(out.status, "Queued")
        m = self.msg(out.message)
        self.assertEqual((m["delivery_status"], m["sender_type"], m["sender_user"], m["private"]), ("Queued", "Agent", "ag@x.com", 0))
        conv = self.w.row("Sales Conversation", self.c)
        self.assertEqual((conv["waiting_since"], conv["ai_mode"], conv["last_message_preview"]), (None, "Human only", "Happy to help"))
        self.assertIsNotNone(conv["first_reply_at"])
        self.assertEqual(len(self.w.enqueued), 1)
        self.assertEqual(self.w.enqueued[0][1]["message"], out.message)
        self.assertEqual(self.w.enqueued[0][1]["job_id"], f"conv-send:{out.message}")

    def test_refusals(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
        with self.assertRaises(PermissionDenied):
            self.messages.send_reply(CO, self.c, "view@x.com", "hi")
        with self.assertRaises(PermissionDenied):
            self.messages.send_reply("Other Ltd", self.c, "out@x.com", "hi")
        with self.assertRaises(ValidationFailed):
            self.messages.send_reply(CO, self.c, "ag@x.com", "   ")
        self.w.row("Conv Inbox", "IN-A")["enabled"] = 0
        with self.assertRaises(ValidationFailed):
            self.messages.send_reply(CO, self.c, "adm@x.com", "hi")
        with self.assertRaises(PermissionDenied):  # a turned-off inbox is gone for agents
            self.messages.send_reply(CO, self.c, "ag@x.com", "hi")
        self.assertEqual(self.all_msgs(message_type="Outgoing"), [])

    def test_blocked_contact_and_suppressed_contact(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        self.w.add("Conv Contact Profile", company=CO, prospect="P1", blocked=1)
        with self.assertRaises(ValidationFailed):
            self.messages.send_reply(CO, self.c, "ag@x.com", "hi")
        self.w.tables["Conv Contact Profile"].clear()
        self.messages.policy_context = lambda company, prospect: {"suppressed": True, "consent": None, "kill_switch": False,
                                                                  "channel_allows": True}
        with self.assertRaises(ValidationFailed):
            self.messages.send_reply(CO, self.c, "ag@x.com", "hi")

    def test_closed_reply_window_of_a_chat_app(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        self.adapter = F.FakeChannelAdapter("Website", window_hours=24)
        self.w.row("Sales Conversation", self.c)["last_inbound_at"] = self.service.to_site(
            self.service.utcnow() - timedelta(hours=30))
        with self.assertRaises(ValidationFailed) as caught:
            self.messages.send_reply(CO, self.c, "ag@x.com", "hi")
        self.assertIn("template", str(caught.exception))

    def test_attachments_are_refused_when_the_inbox_does_not_take_them(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        from reckon_sales_agent.conversations.types import AttachmentRef
        with self.assertRaises(ValidationFailed):
            self.messages.send_reply(CO, self.c, "ag@x.com", "see file", (AttachmentRef("d1", "a.pdf", "application/pdf", 10),))


class Delivery(Base):
    def queued(self, text="Hello"):
        return self.messages.send_reply(CO, self.c, "ag@x.com", text).message

    def test_sent_once_even_if_the_job_runs_twice(self):
        name = self.queued()
        self.assertTrue(self.messages.deliver(CO, name).ok)
        self.assertTrue(self.messages.deliver(CO, name).ok)
        self.assertEqual(len(self.adapter.sent), 1)
        self.assertEqual(self.msg(name)["delivery_status"], "Sent")
        self.assertTrue(self.msg(name)["external_id"].startswith("c1:"))

    def test_failure_is_plain_and_retryable(self):
        from reckon_sales_agent.conversations.types import SendResult
        name = self.queued()
        self.adapter.fail_next = SendResult(ok=False, external_id=None, error="The channel is down", retryable=True)
        self.assertFalse(self.messages.deliver(CO, name).ok)
        self.assertEqual((self.msg(name)["delivery_status"], self.msg(name)["delivery_error"]), ("Failed", "The channel is down"))
        self.messages.retry_delivery(CO, name, "ag@x.com")
        self.assertEqual(self.msg(name)["delivery_status"], "Queued")
        self.assertTrue(self.messages.deliver(CO, name).ok)
        self.assertEqual(len(self.adapter.sent), 1)

    def test_an_exception_in_the_adapter_does_not_leak(self):
        name = self.queued()
        self.adapter.send = lambda *a: (_ for _ in ()).throw(RuntimeError("token=abc123 secret"))
        result = self.messages.deliver(CO, name)
        self.assertFalse(result.ok)
        self.assertNotIn("abc123", str(result.error) + self.msg(name)["delivery_error"])
        self.assertTrue(all("abc123" not in str(e) for e in self.w.errors))

    def test_a_row_found_sending_is_never_sent_again(self):
        name = self.queued()
        self.w.frappe.db.set_value("Sales Chat Message", name, "delivery_status", "Sending")
        self.msg(name)["modified"] = self.service.to_site(self.service.utcnow() - timedelta(minutes=1))  # fresh, whatever today is
        self.assertFalse(self.messages.deliver(CO, name).ok)  # fresh: another worker has it
        self.assertEqual(self.msg(name)["delivery_status"], "Sending")
        self.msg(name)["modified"] = self.service.to_site(self.service.utcnow() - timedelta(minutes=6))
        self.assertFalse(self.messages.deliver(CO, name).ok)
        self.assertEqual((self.msg(name)["delivery_status"], self.msg(name)["delivery_error"]),
                         ("Failed", self.messages.UNCONFIRMED))
        self.assertEqual(self.adapter.sent, [])

    def test_the_idempotency_key_is_passed_when_the_adapter_takes_one(self):
        name = self.queued()
        seen = {}
        real = self.adapter.send
        self.adapter.send = lambda inbox, message, idempotency_key=None: (seen.update(key=idempotency_key), real(inbox, message))[1]
        self.messages.deliver(CO, name)
        self.assertEqual(seen["key"], name)

    def test_the_channel_gets_the_inboxs_connected_account(self):
        """A Messenger reply failed with 'Connect your Messenger account first' because the send step handed the channel an
        inbox reference without its settings."""
        row = self.w.row("Conv Inbox", "IN-A")
        row.update(channel_type="Website", social_account="ACC-1", company=CO)
        seen = {}
        real = self.adapter.send
        self.adapter.send = lambda inbox, message: (seen.update(settings=dict(inbox.settings)), real(inbox, message))[1]
        self.messages.deliver(CO, self.queued())
        self.assertEqual(seen["settings"].get("social_account"), "ACC-1")

    def test_retry_only_for_failed(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        with self.assertRaises(ValidationFailed):
            self.messages.retry_delivery(CO, self.queued(), "ag@x.com")

    def test_suppression_after_queueing_stops_the_send(self):
        name = self.queued()
        self.w.add("Conv Contact Profile", company=CO, prospect="P1", blocked=1)
        self.assertFalse(self.messages.deliver(CO, name).ok)
        self.assertEqual(self.adapter.sent, [])
        self.assertEqual(self.msg(name)["delivery_status"], "Failed")

    def test_the_survey_marker_becomes_a_link_only_at_delivery(self):
        out = self.messages.send_reply(CO, self.c, "ag@x.com", "Rate us: " + self.messages.RATE_LINK_MARKER)
        from reckon_sales_agent.conversations import csat
        csat.link_for_message = lambda company, message: "https://desk.example.com/rate/TOKEN123"
        self.messages.deliver(CO, out.message)
        self.assertIn("TOKEN123", self.adapter.sent[0].text)
        self.assertNotIn("TOKEN123", self.msg(out.message)["body_text"])


class Drafts(Base):
    def draft(self, sender="Assistant"):
        return self.w.add("Sales Chat Message", company=CO, conversation=self.c, prospect="P1", message_type="Outgoing",
                          sender_type=sender, delivery_status="Pending approval", body_text="Draft text", text="Draft text",
                          private=0)["name"]

    def test_a_person_approves_and_may_edit(self):
        name = self.draft()
        out = self.messages.approve_draft(CO, name, "ag@x.com", "Edited text")
        self.assertEqual(out.status, "Queued")
        m = self.msg(name)
        self.assertEqual((m["body_text"], m["sender_user"], m["delivery_status"]), ("Edited text", "ag@x.com", "Queued"))
        self.assertEqual(len(self.w.enqueued), 1)

    def test_only_a_person_with_reply_permission_approves(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        name = self.draft()
        for actor in ("assistant", "system", "rule:Auto", "view@x.com", "out@x.com"):
            with self.assertRaises(PermissionDenied, msg=actor):
                self.messages.approve_draft(CO, name, actor)
        self.assertEqual(self.msg(name)["delivery_status"], "Pending approval")
        self.assertEqual(self.w.enqueued, [])

    def test_discard_and_wrong_state(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        name = self.draft()
        self.messages.edit_draft(CO, name, "ag@x.com", "Better")
        self.messages.discard_draft(CO, name, "ag@x.com")
        self.assertEqual(self.msg(name)["delivery_status"], "Cancelled")
        for fn in (lambda: self.messages.approve_draft(CO, name, "ag@x.com"), lambda: self.messages.discard_draft(CO, name, "ag@x.com"),
                   lambda: self.messages.edit_draft(CO, name, "ag@x.com", "x")):
            with self.assertRaises(ValidationFailed):
                fn()


class AssistantAndRules(Base):
    def answer(self, text="The answer"):
        from reckon_sales_agent.conversations.types import AssistantAnswer, SendDecision
        decision = lambda outcome: SendDecision(outcome, ("because",))  # noqa: E731
        return AssistantAnswer("ANS-1", text, (), decision("auto"), "en", None), decision

    def test_only_an_auto_decision_allowed_by_policy_goes_out(self):
        answer, decision = self.answer()
        auto = self.messages.queue_assistant_reply(CO, self.c, answer, decision("auto"))
        self.assertEqual(auto.status, "Queued")
        draft = self.messages.queue_assistant_reply(CO, self.c, answer, decision("draft"))
        self.assertEqual(draft.status, "Pending approval")
        for outcome in ("handoff", "block"):
            out = self.messages.queue_assistant_reply(CO, self.c, answer, decision(outcome))
            self.assertEqual((out.status, out.message), ("Cancelled", ""))
        self.assertEqual(len(self.all_msgs(sender_type="Assistant")), 2)
        self.assertEqual(len(self.w.enqueued), 1)

    def test_kill_switch_turns_auto_into_a_draft_and_blocks_delivery(self):
        self.w.row("Sales Agent Settings", CO)["kill_switch"] = 1
        answer, decision = self.answer()
        out = self.messages.queue_assistant_reply(CO, self.c, answer, decision("auto"))
        self.assertEqual(out.status, "Pending approval")
        self.assertEqual(self.w.enqueued, [])
        queued = self.w.add("Sales Chat Message", company=CO, conversation=self.c, prospect="P1", message_type="Outgoing",
                            sender_type="Assistant", delivery_status="Queued", body_text="x", text="x", private=0)["name"]
        self.assertFalse(self.messages.deliver(CO, queued).ok)
        self.assertEqual(self.adapter.sent, [])

    def test_kill_switch_also_blocks_a_survey_queued_before_it_was_turned_on(self):
        """O-3: a satisfaction survey is automatic (sender System); the switch is re-checked at send time."""
        survey = self.w.add("Sales Chat Message", company=CO, conversation=self.c, prospect="P1", message_type="Outgoing",
                            sender_type="System", delivery_status="Queued", private=0,
                            body_text=f"How did we do? {self.messages.RATE_LINK_MARKER}",
                            text=f"How did we do? {self.messages.RATE_LINK_MARKER}")["name"]
        self.w.row("Sales Agent Settings", CO)["kill_switch"] = 1
        result = self.messages.deliver(CO, survey)
        self.assertFalse(result.ok)
        self.assertIn("kill switch", result.error)
        self.assertEqual(self.adapter.sent, [])

    def test_suppressed_contact_never_gets_an_assistant_message_unseen(self):
        self.messages.policy_context = lambda company, prospect: {"suppressed": True, "consent": None, "kill_switch": False,
                                                                  "channel_allows": True}
        answer, decision = self.answer()
        out = self.messages.queue_assistant_reply(CO, self.c, answer, decision("auto"))
        self.assertNotEqual(out.status, "Queued")

    def test_withdrawn_consent_blocks_a_rule_message(self):
        self.w.add("Conv Contact Profile", company=CO, prospect="P1", consent_state="Withdrawn")
        self.w.add("Conv Canned Response", "CR1", company=CO, scope="Company", body_text="Hi {{contact.name}}")
        from reckon_sales_agent.conversations import canned
        out = self.messages.send_template(CO, self.c, "rule:Auto", "CR1", canned)
        self.assertIsNone(out)
        self.assertEqual(self.all_msgs(sender_type="Rule"), [])
        self.assertEqual(self.adapter.sent, [])

    def test_a_rule_message_uses_only_company_templates(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        from reckon_sales_agent.conversations import canned
        self.w.add("Conv Canned Response", "CR2", company=CO, scope="Personal", body_text="private")
        with self.assertRaises(ValidationFailed):
            self.messages.send_template(CO, self.c, "rule:Auto", "CR2", canned)
        self.w.add("Conv Canned Response", "CR3", company=CO, scope="Company", body_text="Hi {{contact.name}} {{agent.name}}")
        out = self.messages.send_template(CO, self.c, "rule:Auto", "CR3", canned)
        self.assertEqual(self.msg(out.message)["body_text"], "Hi Visitor")
        self.assertEqual(self.msg(out.message)["sender_type"], "Rule")


class ReplyFiles(Base):
    PNG = b"\x89PNG\r\n" + b"x" * 40

    def setUp(self):
        super().setUp()
        import json
        from types import SimpleNamespace
        self.store = {}
        self.w.frappe.cache = SimpleNamespace(
            set_value=lambda k, v, expires_in_sec=None: self.store.__setitem__(k, v),
            get_value=lambda k: self.store.get(k), delete_value=lambda k: self.store.pop(k, None))
        self.w.row("Conv Inbox", "IN-A")["allow_attachments"] = 1
        self.uploaded = []

        def drive(company, name, mime, data):
            from reckon_sales_agent.conversations.types import AttachmentRef
            self.uploaded.append((company, name, mime, len(data)))
            return AttachmentRef(f"drive{len(self.uploaded):012d}", name, mime, len(data), "Skipped")
        self.messages._drive_upload = drive
        self.json = json

    def attach(self, name="photo.png", mime="image/png", data=None, actor="ag@x.com"):
        data = data if data is not None else self.PNG
        token = self.messages.request_upload(CO, self.c, actor, name, mime, len(data))["upload"]
        self.messages.store_upload(CO, self.c, actor, token, data)
        return self.messages.confirm_upload(CO, self.c, actor, token)

    def test_the_three_steps_give_a_reference_and_the_reply_carries_the_file(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        ref = self.attach("../my photo.png")
        self.assertEqual((ref["name"], ref["mime"], ref["size"]), ("my photo.png", "image/png", len(self.PNG)))
        files = self.messages.verified_attachments(CO, self.c, "ag@x.com", [{"drive_file_id": ref["drive_file_id"], "name": "evil.exe", "size": 1}])
        self.assertEqual((files[0].name, files[0].size), ("my photo.png", len(self.PNG)))
        out = self.messages.send_reply(CO, self.c, "ag@x.com", "Here it is", files)
        row = self.msg(out.message)
        self.assertIn(ref["drive_file_id"], row["attachments_json"])
        with self.assertRaises(ValidationFailed):   # one use: the reference is gone after the reply
            self.messages.verified_attachments(CO, self.c, "ag@x.com", [{"drive_file_id": ref["drive_file_id"]}])

    def test_wrong_size_or_wrong_type_or_wrong_bytes_never_reach_drive(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        token = self.messages.request_upload(CO, self.c, "ag@x.com", "a.png", "image/png", 10)["upload"]
        with self.assertRaises(ValidationFailed):
            self.messages.store_upload(CO, self.c, "ag@x.com", token, b"x" * 11)
        with self.assertRaises(ValidationFailed):
            self.messages.store_upload(CO, self.c, "ag@x.com", token, b"MZ" + b"x" * 8)   # a program renamed .png
        for bad in ("application/x-msdownload", "text/html", "image/svg+xml"):
            with self.assertRaises(ValidationFailed):
                self.messages.request_upload(CO, self.c, "ag@x.com", "a", bad, 10)
        for size in (0, self.messages.REPLY_FILE_MAX + 1):
            with self.assertRaises(ValidationFailed):
                self.messages.request_upload(CO, self.c, "ag@x.com", "a.png", "image/png", size)
        self.assertEqual(self.uploaded, [])

    def test_a_token_or_file_of_another_person_or_conversation_is_refused(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
        token = self.messages.request_upload(CO, self.c, "ag@x.com", "a.png", "image/png", len(self.PNG))["upload"]
        for call in (lambda: self.messages.store_upload(CO, self.c, "mgr@x.com", token, self.PNG),
                     lambda: self.messages.store_upload(CO, "SC-OTHER", "ag@x.com", token, self.PNG)):
            with self.assertRaises((ValidationFailed, PermissionDenied)):
                call()
        ref = self.attach()
        with self.assertRaises((ValidationFailed, PermissionDenied)):
            self.messages.verified_attachments(CO, self.c, "mgr@x.com", [{"drive_file_id": ref["drive_file_id"]}])
        with self.assertRaises(ValidationFailed):
            self.messages.verified_attachments(CO, self.c, "ag@x.com", [{"drive_file_id": "made-up-file-id-123"}])

    def test_the_upload_is_stored_once_and_only_where_files_are_allowed(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        token = self.messages.request_upload(CO, self.c, "ag@x.com", "a.png", "image/png", len(self.PNG))["upload"]
        self.messages.store_upload(CO, self.c, "ag@x.com", token, self.PNG)
        with self.assertRaises(ValidationFailed):
            self.messages.store_upload(CO, self.c, "ag@x.com", token, self.PNG)
        self.w.row("Conv Inbox", "IN-A")["allow_attachments"] = 0
        with self.assertRaises(ValidationFailed):
            self.messages.request_upload(CO, self.c, "ag@x.com", "a.png", "image/png", 10)
        self.w.row("Conv Inbox", "IN-A")["allow_attachments"] = 1
        self.w.row("Conv Inbox", "IN-A")["channel_type"] = "WhatsApp"
        with self.assertRaises(ValidationFailed):
            self.messages.request_upload(CO, self.c, "ag@x.com", "a.png", "image/png", 10)

    def test_file_type_check_is_on_the_bytes(self):
        M = self.messages
        self.assertTrue(M.file_type_ok("application/pdf", b"%PDF-1.7"))
        self.assertTrue(M.file_type_ok("audio/webm", b"\x1a\x45\xdf\xa3\x00"))
        self.assertTrue(M.file_type_ok("audio/mp4", b"\x00\x00\x00\x18ftypmp42"))
        self.assertTrue(M.file_type_ok("text/plain", b"hello"))
        self.assertFalse(M.file_type_ok("text/plain", b"a\x00b"))
        self.assertFalse(M.file_type_ok("image/png", b"<html>"))
        self.assertEqual(M.clean_file_name("C:\\x\\a<b>.pdf"), "a_b_.pdf")
        self.assertEqual(M.clean_file_name("..."), "file")


if __name__ == "__main__":
    unittest.main()
