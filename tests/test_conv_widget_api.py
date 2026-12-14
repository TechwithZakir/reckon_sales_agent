"""The website widget's server logic end to end on in-memory fakes (CA3): sessions, messages, isolation, abuse, uploads."""
import base64
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from conv_widget_fakes import KEY_A, KEY_B, World  # noqa: E402

from reckon_sales_agent.conversations.widget import service  # noqa: E402
from reckon_sales_agent.conversations.widget import session as sessions

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


def refused(test, fn, status=None):
    with test.assertRaises(service.WidgetError) as ctx:
        fn()
    if status:
        test.assertEqual(ctx.exception.status, status)
    return ctx.exception


class OpenTests(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)

    def test_open_gives_public_config_and_a_token_without_company_or_key(self):
        out = self.w.open()
        self.assertFalse(out["resumed"])
        claims = sessions.verify_token(out["token"], self.w.clock.now)
        self.assertEqual(claims.inbox, "INBOX-A")
        blob = repr(out["config"])
        for secret in ("Company A", KEY_A, "INBOX-A"):
            self.assertNotIn(secret, blob)

    def test_unknown_malformed_off_and_no_origin_keys_all_answer_alike(self):
        self.w.store.add_company("Company C", "INBOX-C", "CCCCCCCCCCCCCCCCCCCCCCCC", "")  # empty allowlist: off
        errors = set()
        for key in ("nope", "", "X" * 24, "CCCCCCCCCCCCCCCCCCCCCCCC", KEY_A.lower(), "A" * 500):
            err = refused(self, lambda key=key: self.w.open(key), 404)
            errors.add(err.message)
        self.assertEqual(len(errors), 1)

    def test_a_good_token_resumes_and_a_bad_one_starts_fresh(self):
        first = self.w.open()
        again = self.w.open(token=first["token"])
        self.assertTrue(again["resumed"])
        fresh = self.w.open(token=first["token"][:-4] + "AAAA")
        self.assertFalse(fresh["resumed"])
        self.assertNotEqual(sessions.verify_token(fresh["token"], self.w.clock.now).session_id,
                            sessions.verify_token(first["token"], self.w.clock.now).session_id)

    def test_a_token_of_company_a_does_not_resume_on_company_b(self):
        token = self.w.open(KEY_A)["token"]
        other = self.w.open(KEY_B, token=token)
        self.assertFalse(other["resumed"])
        self.assertEqual(sessions.verify_token(other["token"], self.w.clock.now).inbox, "INBOX-B")

    def test_new_sessions_are_capped_per_ip(self):
        out = []
        for _ in range(25):
            try:
                self.w.open(ip="same-ip")
                out.append(True)
            except service.WidgetError as exc:
                out.append(exc.status)
        self.assertIn(429, out)
        self.assertEqual(out[:20], [True] * 20)

    def test_away_message_and_hide_mode(self):
        cfg, box = self.w.store.configs[KEY_A]
        box["away_message"] = "We are back at 9."
        box["business_hours"] = "HRS"
        import reckon_sales_agent.conversations.widget.config as wc
        original = wc.inbox_open_now
        wc.inbox_open_now = lambda inbox, now=None: False
        try:
            self.assertEqual(self.w.open()["config"]["away_message"], "We are back at 9.")
            cfg["offhours_mode"] = "Hide"
            out = self.w.open(ip="ip9")["config"]
            self.assertTrue(out["hidden"])
            self.assertEqual(out["away_message"], "")
        finally:
            wc.inbox_open_now = original


class SendTests(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)
        self.token = self.w.open()["token"]

    def test_message_reaches_intake_with_server_side_company_and_safe_fields(self):
        out = self.w.send(self.token, "Price for 100 units?", "msg-00001",
                          prechat={"name": "Rahim", "email": "rahim@example.com", "consent": True},
                          page_url="https://a.example.com/p?secret=1#frag")
        self.assertTrue(out["id"])
        company, inbound = self.w.received[0]
        self.assertEqual(company, "Company A")
        self.assertEqual((inbound.channel, inbound.inbox, inbound.verified_identity), ("Website", "INBOX-A", False))
        self.assertEqual(inbound.meta["page_url"], "https://a.example.com/p")
        self.assertTrue(inbound.meta["consent_given"])
        sid = sessions.verify_token(self.token, self.w.clock.now).session_id
        self.assertEqual((inbound.thread_ref, inbound.external_id), (sid, f"web:{sid}:msg-00001"))

    def test_the_conversation_is_tied_to_the_visitor_session_so_the_thread_can_be_found_again(self):
        self.w.send(self.token, "Hello", "msg-00003")
        sid = sessions.verify_token(self.token, self.w.clock.now).session_id
        links = getattr(self.w.svc.store, "links", {})
        self.assertEqual(list(links), [("Company A", sid)])

    def test_same_message_twice_is_one_message(self):
        self.w.send(self.token, "Hello", "msg-00002")
        again = self.w.send(self.token, "Hello", "msg-00002")
        self.assertTrue(again["duplicate"])
        self.assertEqual(len(self.w.received), 1)

    def test_oversize_empty_and_control_text(self):
        refused(self, lambda: self.w.send(self.token, "x" * 2001), 400)
        refused(self, lambda: self.w.send(self.token, "   "), 400)
        refused(self, lambda: self.w.send(self.token, "\x00\x01"), 400)
        refused(self, lambda: self.w.send(self.token, "hi", client_id="bad id!"), 400)
        self.w.send(self.token, "ok\x00\u202ehidden", "msg-00003")
        self.assertNotIn("\x00", self.w.received[0][1].text)
        self.assertNotIn("\u202e", self.w.received[0][1].text)

    def test_xss_payloads_are_stored_raw_and_never_marked_up(self):
        payloads = ['<script>alert(1)</script>', '"><img src=x onerror=alert(1)>', "javascript:alert(1)", "{{7*7}}",
                    "<svg/onload=alert(1)>", "' OR 1=1 --"]
        for i, text in enumerate(payloads):
            self.w.clock.advance(seconds=30)
            self.w.send(self.token, text, f"xss-{i:05d}")
        self.assertEqual([m.text for _, m in self.w.received], payloads)  # untouched: rendering uses textContent
        self.assertTrue(all(m.html is None for _, m in self.w.received))

    def test_forged_expired_and_cross_session_tokens(self):
        for token in ("", "nope", self.token[:-3] + "AAA", None):
            refused(self, lambda token=token: self.w.send(token, "hi", "msg-00004"), 401)
        self.w.clock.advance(hours=25)
        refused(self, lambda: self.w.send(self.token, "hi", "msg-00005"), 401)
        self.assertEqual(self.w.received, [])

    def test_revoked_token_is_rejected_everywhere(self):
        sid = sessions.verify_token(self.token, self.w.clock.now).session_id
        self.w.store.sessions[sid]["token_version"] = 2  # what revoke_session does
        refused(self, lambda: self.w.send(self.token, "hi", "msg-00006"), 401)
        refused(self, lambda: service.poll_messages(self.w.svc, self.token, None, "ip1"), 401)
        refused(self, lambda: service.typing(self.w.svc, self.token, "ip1"), 401)

    def test_inbox_switched_off_closes_open_sessions_too(self):
        self.w.store.configs[KEY_A][0]["allowed_origins"] = ""
        refused(self, lambda: self.w.send(self.token, "hi", "msg-00007"), 404)

    def test_replay_of_an_old_valid_token_after_session_deleted(self):
        sid = sessions.verify_token(self.token, self.w.clock.now).session_id
        del self.w.store.sessions[sid]
        refused(self, lambda: self.w.send(self.token, "hi", "msg-00008"), 401)

    def test_flood_is_limited_per_session(self):
        outcomes = []
        for i in range(60):
            self.w.clock.advance(seconds=2)
            try:
                self.w.send(self.token, f"question number {i}", f"flood-{i:05d}")
                outcomes.append(200)
            except service.WidgetError as exc:
                outcomes.append(exc.status)
        self.assertIn(429, outcomes)
        self.assertLessEqual(len(self.w.received), 31)

    def test_spam_is_held_back_silently_and_blocks_the_session(self):
        out = self.w.send(self.token, "FREE MONEY click here http://a.com http://b.com http://c.com", "spam-00001")
        self.assertIsNone(out["id"])
        self.assertEqual(self.w.received, [])
        sid = sessions.verify_token(self.token, self.w.clock.now).session_id
        self.assertEqual(self.w.store.blocked, [sid])
        out = self.w.send(self.token, "a perfectly fine question", "spam-00002")
        self.assertIsNone(out["id"])  # a blocked session stays blocked, and is not told
        self.assertEqual(self.w.received, [])

    def test_honeypot(self):
        out = self.w.send(self.token, "hello", "hp-000001", signals={"honeypot": "gotcha"})
        self.assertIsNone(out["id"])
        self.assertEqual(self.w.received, [])

    def test_prechat_rules(self):
        cfg = self.w.store.configs[KEY_A][0]
        cfg["collect_email_mode"] = "Required"
        refused(self, lambda: self.w.send(self.token, "hi", "pre-000001"), 400)
        refused(self, lambda: self.w.send(self.token, "hi", "pre-000002", prechat={"email": "not-an-email"}), 400)
        cfg["consent_text"] = "I agree to be contacted."
        refused(self, lambda: self.w.send(self.token, "hi", "pre-000003", prechat={"email": "a@b.co"}), 400)  # no consent
        self.w.send(self.token, "hi", "pre-000004", prechat={"email": "a@b.co", "consent": True})
        self.assertEqual(self.w.received[0][1].sender_email, "a@b.co")

    def test_intake_failure_gives_a_plain_retryable_error(self):
        self.w.intake_error = RuntimeError("db down with secret details")
        err = refused(self, lambda: self.w.send(self.token, "hi", "fail-00001"), 503)
        self.assertNotIn("secret", err.message)


class IsolationTests(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)
        self.ta = self.w.open(KEY_A)["token"]
        self.tb = self.w.open(KEY_B)["token"]
        self.sa = sessions.verify_token(self.ta, self.w.clock.now).session_id
        self.sb = sessions.verify_token(self.tb, self.w.clock.now).session_id

    def test_each_visitor_sees_only_their_own_thread(self):
        self.w.send(self.ta, "A visitor secret question", "iso-000001")
        self.w.send(self.tb, "B visitor secret question", "iso-000002", ip="ip2")
        self.w.store.add_agent_reply("Company A", self.sa, "Reply for A")
        self.w.store.add_agent_reply("Company B", self.sb, "Reply for B")
        a = service.poll_messages(self.w.svc, self.ta, None, "ip1")["messages"]
        b = service.poll_messages(self.w.svc, self.tb, None, "ip2")["messages"]
        self.assertEqual([m["text"] for m in a], ["A visitor secret question", "Reply for A"])
        self.assertEqual([m["text"] for m in b], ["B visitor secret question", "Reply for B"])

    def test_private_notes_drafts_and_failed_replies_are_never_shown(self):
        self.w.send(self.ta, "hello", "iso-000003")
        self.w.store.add_agent_reply("Company A", self.sa, "internal note", private=True)
        self.w.store.add_agent_reply("Company A", self.sa, "draft waiting", status="Pending approval")
        self.w.store.add_agent_reply("Company A", self.sa, "failed one", status="Failed")
        self.w.store.add_agent_reply("Company A", self.sa, "visible", status="Sent")
        texts = [m["text"] for m in service.poll_messages(self.w.svc, self.ta, None, "ip1")["messages"]]
        self.assertEqual(texts, ["hello", "visible"])

    def test_a_session_id_swapped_into_a_token_of_another_company_is_useless(self):
        # B's token names B's inbox; even if someone tried to use it against A's data, the thread is by (company, session).
        self.w.send(self.ta, "A only", "iso-000004")
        self.assertEqual(service.poll_messages(self.w.svc, self.tb, None, "ip2")["messages"], [])

    def test_company_comes_from_the_session_row(self):
        self.w.send(self.tb, "for B", "iso-000005", ip="ip2")
        self.assertEqual(self.w.received[-1][0], "Company B")

    def test_poll_cursor_and_hints(self):
        self.w.send(self.ta, "hello", "poll-00001")
        first = service.poll_messages(self.w.svc, self.ta, None, "ip1")
        last = first["messages"][-1]["at"]
        self.w.clock.advance(seconds=10)
        self.w.store.add_agent_reply("Company A", self.sa, "later")
        nxt = service.poll_messages(self.w.svc, self.ta, last, "ip1")
        self.assertEqual([m["text"] for m in nxt["messages"]], ["later"])
        idle = service.poll_messages(self.w.svc, self.ta, nxt["messages"][-1]["at"], "ip1")
        self.assertEqual(idle["messages"], [])
        self.assertGreater(idle["poll_seconds"], nxt["poll_seconds"])

    def test_token_is_refreshed_before_it_runs_out(self):
        self.w.clock.advance(hours=14)
        out = service.poll_messages(self.w.svc, self.ta, None, "ip1")
        self.assertIn("token", out)
        sessions.verify_token(out["token"], self.w.clock.now + timedelta(hours=20))

    def test_typing_is_published_only_for_the_visitors_own_conversation(self):
        service.typing(self.w.svc, self.ta, "ip1")
        self.assertEqual(self.w.published, [])  # no conversation yet
        self.w.send(self.ta, "hi", "typ-000001")
        service.typing(self.w.svc, self.ta, "ip1")
        company, event = self.w.published[-1]
        self.assertEqual((company, event.type, event.inbox), ("Company A", "typing", "INBOX-A"))


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)
        self.token = self.w.open()["token"]
        self.sid = sessions.verify_token(self.token, self.w.clock.now).session_id

    def allow(self):
        self.w.store.configs[KEY_A][0]["allow_visitor_attachments"] = 1
        self.w.store.configs[KEY_A][1]["allow_attachments"] = 1

    def test_off_by_default(self):
        refused(self, lambda: service.attach_begin(self.w.svc, self.token, "a.png", "image/png", 10, "ip1"), 400)
        refused(self, lambda: self.w.send(self.token, "hi", "att-000001", attachments=["A" * 24]), 400)

    def test_happy_path_goes_to_drive_only(self):
        self.allow()
        begin = service.attach_begin(self.w.svc, self.token, "photo.png", "image/png", len(PNG), "ip1")
        done = service.attach_finish(self.w.svc, self.token, begin["upload"], base64.b64encode(PNG).decode(), "ip1")
        self.assertEqual(done["name"], "photo.png")
        self.w.send(self.token, "see photo", "att-000002", attachments=[begin["upload"]])
        ref = self.w.received[0][1].attachments[0]
        self.assertEqual(self.w.drive.files[ref.drive_file_id][0], "Company A")
        self.assertEqual(self.w.drive.file_rows_created, 0)  # customer media never becomes a Frappe File

    def test_bad_files_and_tickets(self):
        self.allow()
        for name, mime in (("a.php", "image/png"), ("a.exe", "application/octet-stream"), ("a.svg", "image/svg+xml")):
            refused(self, lambda name=name, mime=mime: service.attach_begin(self.w.svc, self.token, name, mime, 10, "ip1"), 400)
        refused(self, lambda: service.attach_begin(self.w.svc, self.token, "a.png", "image/png", 6 * 1024 * 1024, "ip1"), 400)
        begin = service.attach_begin(self.w.svc, self.token, "a.png", "image/png", 10, "ip1")
        refused(self, lambda: service.attach_finish(self.w.svc, self.token, begin["upload"],
                                                    base64.b64encode(b"<html><script>").decode(), "ip1"), 400)
        refused(self, lambda: service.attach_finish(self.w.svc, self.token, begin["upload"], base64.b64encode(PNG).decode(), "ip1"), 400)  # ticket used up
        self.assertEqual(self.w.drive.files, {})

    def test_another_visitors_ticket_cannot_be_used(self):
        self.allow()
        other = self.w.open(ip="ip2")["token"]
        begin = service.attach_begin(self.w.svc, other, "a.png", "image/png", len(PNG), "ip2")
        refused(self, lambda: service.attach_finish(self.w.svc, self.token, begin["upload"], base64.b64encode(PNG).decode(), "ip1"), 400)
        service.attach_finish(self.w.svc, other, begin["upload"], base64.b64encode(PNG).decode(), "ip2")
        refused(self, lambda: self.w.send(self.token, "steal", "att-000003", attachments=[begin["upload"]]), 400)

    def test_drive_down_gives_a_plain_error(self):
        self.allow()
        self.w.drive.unavailable = True
        begin = service.attach_begin(self.w.svc, self.token, "a.png", "image/png", len(PNG), "ip1")
        err = refused(self, lambda: service.attach_finish(self.w.svc, self.token, begin["upload"], base64.b64encode(PNG).decode(), "ip1"), 400)
        self.assertIn("Drive", err.message)

    def test_at_most_three_files(self):
        self.allow()
        refused(self, lambda: self.w.send(self.token, "hi", "att-000004", attachments=["A" * 24] * 4), 400)


class CsatAndTranscriptTests(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)

    def test_csat_validation_and_uniform_refusal(self):
        ok = service.submit_csat(self.w.svc, "good-token-good-token-1234", 5, "great", "ip1")
        self.assertTrue(ok["thanks"])
        for token in ("bad-token-bad-token-12345", "x", "", "<script>"):
            refused(self, lambda token=token: service.submit_csat(self.w.svc, token, 4, None, "ip1"), 410)
        for rating in (0, 6, "x", None, 2.5 if False else "9"):
            refused(self, lambda rating=rating: service.submit_csat(self.w.svc, "good-token-good-token-1234", rating, None, "ip1"), 400)

    def test_csat_comment_is_cleaned_and_capped(self):
        service.submit_csat(self.w.svc, "good-token-good-token-1234", 3, "x\x00" * 2000, "ip1")
        self.assertLessEqual(len(self.w.csat_calls[-1][2]), 1000)
        self.assertNotIn("\x00", self.w.csat_calls[-1][2])

    def test_csat_is_rate_limited(self):
        outcomes = []
        for _ in range(15):
            try:
                service.submit_csat(self.w.svc, "bad-token-bad-token-12345", 3, None, "ip-guess")
            except service.WidgetError as exc:
                outcomes.append(exc.status)
        self.assertIn(429, outcomes)

    def test_transcript_goes_only_to_the_typed_address_with_own_messages(self):
        token = self.w.open()["token"]
        self.w.send(token, "my question", "tr-000001")
        sid = sessions.verify_token(token, self.w.clock.now).session_id
        self.w.store.add_agent_reply("Company A", sid, "our answer")
        self.w.send(self.w.open(KEY_B, ip="ip2")["token"], "someone else", "tr-000002", ip="ip2")
        service.request_transcript(self.w.svc, token, "me@example.com", "ip1")
        to, subject, body = self.w.mails[0]
        self.assertEqual(to, "me@example.com")
        self.assertIn("my question", body)
        self.assertIn("our answer", body)
        self.assertNotIn("someone else", body)
        other = self.w.open(ip="ip3")["token"]
        self.w.send(other, "hello", "tr-000009", ip="ip3")
        refused(self, lambda: service.request_transcript(self.w.svc, other, "not-an-email", "ip3"), 400)
        self.w.clock.advance(days=1)
        third = self.w.open(ip="ip4")["token"]
        self.w.send(third, "hello", "tr-000010", ip="ip4")
        refused(self, lambda: service.request_transcript(self.w.svc, third, "a@b.co\nBcc: x@y.co", "ip4"), 400)

    def test_transcript_limited_to_two_per_session(self):
        token = self.w.open()["token"]
        self.w.send(token, "hello", "tr-000003")
        statuses = []
        for _ in range(4):
            try:
                service.request_transcript(self.w.svc, token, "me@example.com", "ip1")
                statuses.append(200)
            except service.WidgetError as exc:
                statuses.append(exc.status)
        self.assertEqual(statuses[:2], [200, 200])
        self.assertIn(429, statuses)


class SourceRuleTests(unittest.TestCase):
    """Static rules for the guest endpoints (no Frappe needed)."""

    ROOT = Path(__file__).parents[1] / "reckon_sales_agent"

    def test_every_guest_endpoint_is_post_only_and_rate_limited(self):
        source = (self.ROOT / "api_v1_conversations_public.py").read_text(encoding="utf-8")
        blocks = source.split("@frappe.whitelist(")[1:]
        self.assertGreaterEqual(len(blocks), 10)
        for block in blocks:
            head = block.split("\ndef ")[0]
            self.assertIn("allow_guest=True", head)
            self.assertIn('methods=["POST"]', head)
            self.assertIn("@rate_limit(", head)

    def test_no_company_argument_anywhere_public(self):
        source = (self.ROOT / "api_v1_conversations_public.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"data\.get\(\"company")
        self.assertNotIn("form_dict", source)

    def test_staff_endpoints_are_not_guest_and_writes_check_manager(self):
        source = (self.ROOT / "api_v1_conversations_inboxes.py").read_text(encoding="utf-8")
        self.assertNotIn("allow_guest", source)
        for fn in ("save_inbox", "delete_inbox", "save_widget_config", "rotate_widget_key", "create_api_key", "rotate_api_key",
                   "save_api_webhook", "test_channel"):
            body = source.split(f"def {fn}(")[1].split("\n@frappe.whitelist")[0]
            self.assertIn("_manager()", body, fn)
            head = source.split(f"def {fn}(")[0].rsplit("@frappe.whitelist", 1)[1]
            self.assertIn('methods=["POST"]', head, fn)
        for fn in ("list_inboxes", "get_inbox", "get_widget_config", "embed_snippet", "channel_health", "channel_options"):
            head = source.split(f"def {fn}(")[0].rsplit("@frappe.whitelist", 1)[1]
            self.assertIn('methods=["GET"]', head, fn)

    def test_secrets_are_never_returned(self):
        source = (self.ROOT / "api_v1_conversations_inboxes.py").read_text(encoding="utf-8")
        self.assertNotIn("get_password(", source)
        self.assertIn("api_key_hint", source)
        self.assertNotIn('"api_key_hash"', source.split("def _api_view")[1].split("\n\n\n")[0])


if __name__ == "__main__":
    unittest.main()
