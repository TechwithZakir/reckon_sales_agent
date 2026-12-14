"""Email channel (CA3): threading, parsing, sending shape, attachments rule, and the hook wiring."""
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from reckon_sales_agent.conversations.channels import email as em  # noqa: E402
from reckon_sales_agent.conversations.errors import ChannelError  # noqa: E402
from reckon_sales_agent.conversations.types import InboxRef, OutboundMessage, RawInbound  # noqa: E402

APP = Path(__file__).parents[1] / "reckon_sales_agent"
INBOX = InboxRef(company="Company A", name="INBOX-E", channel_type="Email",
                 settings={"mailbox": "sales@acme.test", "email_account": "Sales", "title": "Acme sales"})
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)


def comm(**kw):
    base = {"name": "COMM-1", "message_id": "<m1@mail.example>", "subject": "Quote for 500 pcs", "sender": "Rahim <rahim@buyer.test>",
            "sender_full_name": "Rahim", "content": "<p>Hi,<br>need a quote</p>", "communication_date": NOW}
    base.update(kw)
    return base


def parse(c, known=None, subjects=None, **kw):
    known, subjects = known or {}, subjects or {}
    return em.parse_communication(c, INBOX, known.get, lambda s, who: subjects.get(f"{who}|{s}"), em.html_to_text, **kw)


class ThreadingTests(unittest.TestCase):
    def test_subject_prefixes_are_removed_everywhere(self):
        for subject in ("Re: Quote", "RE: re: Quote", "Fwd: Re: Quote", "Aw: Quote", "Re[2]: Quote", "উত্তর: Quote", "  quote  "):
            self.assertEqual(em.normalise_subject(subject), "quote", subject)

    def test_html_to_text_drops_scripts_and_tags(self):
        self.assertEqual(em.html_to_text("<p>Hi</p><script>alert(1)</script><style>p{}</style><b>there</b>&amp;co"), "Hi\n\nthere&co".replace("\n\n", "\n"))

    def test_message_ids_and_addresses(self):
        self.assertEqual(em.message_ids("<a@x> <b@y>\n <c@z>"), ["a@x", "b@y", "c@z"])
        self.assertEqual(em.message_ids("garbage"), [])
        self.assertEqual(em.addresses('"Rahim K" <Rahim@Buyer.test>, other@x.org'), ["rahim@buyer.test", "other@x.org"])

    def test_in_reply_to_wins_then_references_then_subject(self):
        known = {"parent@x": "ROOT-1", "older@x": "ROOT-2"}.get
        none = lambda s, who: None  # noqa: E731
        self.assertEqual(em.thread_root("me@x", "<parent@x>", "<older@x>", "Re: A", "s@x", known, none), "ROOT-1")
        self.assertEqual(em.thread_root("me@x", "<unknown@x>", "<first@x> <older@x> <unknown@x>", "Re: A", "s@x", known, none), "ROOT-2")
        self.assertEqual(em.thread_root("me@x", None, "<first@x> <never-seen@x>", "Re: A", "s@x", known, none), "first@x")
        self.assertEqual(em.thread_root("me@x", "<gone@x>", None, "Re: A", "s@x", known, none), "gone@x")
        self.assertEqual(em.thread_root("me@x", None, None, "Re: A", "s@x", known, lambda s, who: "ROOT-9" if (s, who) == ("a", "s@x") else None), "ROOT-9")
        self.assertEqual(em.thread_root("me@x", None, None, "Fresh", "s@x", known, none), "me@x")


class ParseTests(unittest.TestCase):
    def test_unknown_sender_makes_a_message_with_typed_fields(self):
        message = parse(comm())
        self.assertEqual((message.channel, message.inbox, message.external_id), ("Email", "INBOX-E", "email:m1@mail.example"))
        self.assertEqual((message.sender_email, message.sender_name, message.thread_ref), ("rahim@buyer.test", "Rahim", "m1@mail.example"))
        self.assertIn("need a quote", message.text)
        self.assertIn("<p>", message.html)  # raw; intake sanitises it
        self.assertFalse(message.verified_identity)  # no SPF/DKIM result recorded: identity not proven

    def test_spf_or_dkim_pass_proves_the_sender(self):
        self.assertTrue(parse(comm(authentication_results="mx.x; spf=pass smtp.mailfrom=buyer.test; dkim=pass")).verified_identity)
        self.assertFalse(parse(comm(authentication_results="spf=fail; dkim=pass")).verified_identity)
        self.assertFalse(parse(comm(authentication_results="")).verified_identity)

    def test_reply_joins_the_existing_thread(self):
        message = parse(comm(message_id="<m2@x>", in_reply_to_message_id="<m1@mail.example>", subject="Re: Quote for 500 pcs"),
                        known={"m1@mail.example": "ROOT-1"})
        self.assertEqual(message.thread_ref, "ROOT-1")

    def test_robots_bounces_and_our_own_address_are_skipped(self):
        for sender in ("MAILER-DAEMON@x.org", "postmaster@x.org", "no-reply@shop.test", "noreply@shop.test",
                       "Acme <sales@acme.test>", ""):
            self.assertIsNone(parse(comm(sender=sender)), sender)

    def test_hostile_content_is_kept_as_data_and_bounded(self):
        message = parse(comm(content="<script>alert(1)</script>" + "x" * 500_000, subject="<img onerror=x>"))
        self.assertLessEqual(len(message.html), em.MAX_HTML)
        self.assertLessEqual(len(message.text), em.MAX_TEXT)
        self.assertNotIn("\n" + "\r", message.meta["subject"])

    def test_missing_id_is_an_error_not_a_guess(self):
        with self.assertRaises(ChannelError):
            parse(comm(message_id="", name=""))

    def test_attachments_and_drops_are_recorded(self):
        message = parse(comm(), dropped=2)
        self.assertEqual(message.meta["attachments_dropped"], 2)


class AdapterTests(unittest.TestCase):
    def adapter(self, mailer=None, context=None):
        self.args = []

        def default(args):
            self.args.append(args)
            return "<out1@acme.test>"
        return em.EmailAdapter(mailer=mailer or default, context=context or (lambda m: {
            "email": "rahim@buyer.test", "in_reply_to": "COMM-1", "subject": "Re: Quote"}))

    def test_internal_copy_only(self):
        adapter = self.adapter()
        body = json.dumps({"source": "frappe_mail", "communication": comm(communication_date=NOW.isoformat())}).encode()
        raw = RawInbound(headers={}, body=body)
        self.assertTrue(adapter.verify_inbound(raw, INBOX))
        self.assertEqual(len(adapter.parse_inbound(raw, INBOX)), 1)
        spoof = RawInbound(headers={}, body=json.dumps({"communication": comm(communication_date="2026-12-14T09:00:00")}).encode())
        self.assertFalse(adapter.verify_inbound(spoof, INBOX))
        with self.assertRaises(ChannelError):
            adapter.parse_inbound(spoof, INBOX)

    def test_reply_goes_out_from_the_inbox_address_threaded_and_escaped(self):
        adapter = self.adapter()
        result = adapter.send(INBOX, OutboundMessage(message="M1", conversation="CONV-1", text="Hello <b>Rahim</b>\nBest",
                                                     attachments=(), reply_to_external_id="email:m1@mail.example"))
        self.assertTrue(result.ok)
        args = self.args[0]
        self.assertEqual((args["sender"], args["recipients"], args["in_reply_to"], args["subject"]),
                         ("sales@acme.test", "rahim@buyer.test", "COMM-1", "Re: Quote"))
        self.assertIn("&lt;b&gt;", args["content"])
        self.assertNotIn("<b>", args["content"])
        self.assertEqual(args["conversation"], "CONV-1")

    def test_no_address_or_mailbox_is_a_plain_final_failure(self):
        out = OutboundMessage(message="M1", conversation="C", text="hi", attachments=(), reply_to_external_id=None)
        result = self.adapter(context=lambda m: {"email": None, "in_reply_to": None, "subject": ""}).send(INBOX, out)
        self.assertEqual((result.ok, result.retryable), (False, False))
        nobox = InboxRef(company="Company A", name="X", channel_type="Email", settings={})
        self.assertFalse(self.adapter().send(nobox, out).ok)

    def test_header_injection_in_the_recipient_is_not_possible(self):
        args = em.build_send_args("sales@acme.test", "rahim@buyer.test\r\nBcc: evil@x.test", "hi", "Re: x\r\nBcc: e@x.test", None, "Acme")
        self.assertEqual(args["recipients"], "rahim@buyer.test")
        self.assertEqual(args["subject"].count("\n") + args["subject"].count("\r"), 2)  # kept as plain text; Frappe's mail layer encodes headers
        with self.assertRaises(ChannelError):
            em.build_send_args("sales@acme.test", "no address here", "hi", "s", None, None)

    def test_health(self):
        adapter = self.adapter()
        self.assertFalse(adapter.health(InboxRef("C", "I", "Email", {})).ok)
        self.assertFalse(adapter.health(InboxRef("C", "I", "Email", {"email_account": "S"})).ok)
        self.assertTrue(adapter.health(INBOX).ok)


class WiringTests(unittest.TestCase):
    def test_the_mail_hook_asks_conversations_first(self):
        source = (APP / "agents" / "email_threads.py").read_text(encoding="utf-8")
        body = source.split("def _file(")[1]
        self.assertLess(body.index("route_inbound(doc)"), body.index("_lead(doc)"))

    def test_attachments_leave_frappe_files(self):
        source = (APP / "conversations" / "channels" / "email.py").read_text(encoding="utf-8")
        move = source.split("def move_attachments(")[1].split("\ndef ")[0]
        self.assertIn("drive_upload", move)
        self.assertIn('frappe.delete_doc("File"', move)  # the Frappe copy is removed, in a finally block
        self.assertIn("finally:", move)

    def test_one_company_only(self):
        source = (APP / "conversations" / "channels" / "email.py").read_text(encoding="utf-8")
        self.assertIn('len({m["company"] for m in matches}) != 1', source)  # a mailbox shared by two Companies is never guessed


if __name__ == "__main__":
    unittest.main()
