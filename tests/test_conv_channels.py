"""Channel adapter contract tests (CA3): the registry, every adapter's shape, Telegram stub, Meta and WhatsApp wrappers."""
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from conv_fakes import FakeChannelAdapter  # noqa: E402

from reckon_sales_agent.conversations.channels import base  # noqa: E402
from reckon_sales_agent.conversations.channels.meta import MetaAdapter  # noqa: E402
from reckon_sales_agent.conversations.channels.telegram import TelegramAdapter  # noqa: E402
from reckon_sales_agent.conversations.channels.web import WebAdapter  # noqa: E402
from reckon_sales_agent.conversations.channels.whatsapp import WhatsAppAdapter, inbound_from_doc  # noqa: E402
from reckon_sales_agent.conversations.errors import ChannelError, ChannelNotAvailable, InvalidToken  # noqa: E402
from reckon_sales_agent.conversations.types import (  # noqa: E402
    ChannelCapabilities,
    ConversationRef,
    InboxRef,
    OutboundMessage,
    RawInbound,
    SendResult,
)

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
SECRET = "app-secret"


def out(text="Thanks for writing", **kw):
    base_args = dict(message="MSG-1", conversation="CONV-1", text=text, attachments=(), reply_to_external_id=None)
    base_args.update(kw)
    return OutboundMessage(**base_args)


def ref(channel, **settings):
    return InboxRef(company="Company A", name="INBOX-1", channel_type=channel, settings=settings)


def conversation(channel, last_inbound=None):
    return ConversationRef(company="Company A", name="CONV-1", inbox="INBOX-1", channel=channel, thread_ref="t1",
                           last_inbound_at=last_inbound)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        base.reset_registry()
        self.addCleanup(base.reset_registry)

    def test_every_channel_type_has_an_adapter_of_the_right_type(self):
        for channel in ("Website", "Email", "WhatsApp", "Messenger", "Instagram", "Telegram", "API"):
            adapter = base.get_adapter(channel)
            self.assertEqual(adapter.channel_type, channel)
            self.assertIsInstance(adapter.capabilities, ChannelCapabilities)
            for method in ("verify_inbound", "parse_inbound", "send", "health", "can_reply"):
                self.assertTrue(callable(getattr(adapter, method)), f"{channel}.{method}")

    def test_unknown_channel_is_a_plain_error(self):
        with self.assertRaises(ChannelError) as ctx:
            base.get_adapter("Carrier Pigeon")
        self.assertEqual(ctx.exception.message_for_user, "This channel is not set up.")

    def test_register_replaces_and_rejects_non_adapters(self):
        fake = FakeChannelAdapter("Website")
        base.register_adapter(fake)
        self.assertIs(base.get_adapter("Website"), fake)
        with self.assertRaises(ChannelError):
            base.register_adapter(object())

    def test_reply_windows_are_24_hours_for_whatsapp_and_meta_only(self):
        self.assertEqual(base.get_adapter("WhatsApp").capabilities.reply_window_hours, 24)
        self.assertEqual(base.get_adapter("Messenger").capabilities.reply_window_hours, 24)
        self.assertEqual(base.get_adapter("Instagram").capabilities.reply_window_hours, 24)
        for channel in ("Website", "Email", "API"):
            self.assertIsNone(base.get_adapter(channel).capabilities.reply_window_hours)


class DeliveryRuleTests(unittest.TestCase):
    def test_retry_schedule_backs_off_then_gives_up(self):
        delays = [base.retry_delay(n) for n in range(1, 8)]
        self.assertEqual(delays[:5], list(base.RETRY_DELAYS))
        self.assertIsNone(delays[5])
        self.assertTrue(all(a < b for a, b in zip(base.RETRY_DELAYS, base.RETRY_DELAYS[1:], strict=False)))

    def test_idempotency_key_is_stable_per_message(self):
        self.assertEqual(base.idempotency_key("MSG-9"), base.idempotency_key("MSG-9"))
        self.assertNotEqual(base.idempotency_key("MSG-9"), base.idempotency_key("MSG-8"))

    def test_http_classification(self):
        self.assertEqual(base.classify_http(200), (True, False))
        self.assertEqual(base.classify_http(204), (True, False))
        for status in (408, 425, 429, 500, 503):
            self.assertEqual(base.classify_http(status), (False, True))
        for status in (400, 401, 403, 404):
            self.assertEqual(base.classify_http(status), (False, False))

    def test_send_through_never_leaks_errors(self):
        class Boom:
            channel_type = "Website"

            def send(self, inbox, message):
                raise RuntimeError("secret token abc123 in the traceback")

        result = base.send_through(Boom(), ref("Website"), out())
        self.assertFalse(result.ok)
        self.assertTrue(result.retryable)
        self.assertNotIn("abc123", result.error)

        class Down:
            def send(self, inbox, message):
                raise ChannelNotAvailable("Telegram is coming soon.")

        result = base.send_through(Down(), ref("Telegram"), out())
        self.assertEqual((result.ok, result.retryable), (False, False))

        class Odd:
            def send(self, inbox, message):
                return "ok"

        self.assertFalse(base.send_through(Odd(), ref("API"), out()).ok)

    def test_window_rule(self):
        self.assertTrue(base.window_reply(NOW - timedelta(hours=23), NOW, 24, "WhatsApp").open)
        closed = base.window_reply(NOW - timedelta(hours=25), NOW, 24, "WhatsApp")
        self.assertFalse(closed.open)
        self.assertTrue(closed.needs_template)
        self.assertIn("template", closed.reason)
        self.assertTrue(base.window_reply(None, NOW, 24, "WhatsApp").open)


class TelegramTests(unittest.TestCase):
    SECRET = "s3cret-s3cret-s3cret"

    def setUp(self):
        self.sent = []

        def sender(inbox, chat_id, text):
            self.sent.append((inbox.name, chat_id, text))
            return f"telegram:{chat_id}:9"

        self.adapter = TelegramAdapter(sender=sender, context=lambda m: {"thread_ref": "555"})
        self.inbox = ref("Telegram", telegram_secret=self.SECRET, enabled=1)

    def update(self, **message):
        base_msg = {"message_id": 7, "date": 1781000000, "chat": {"id": 555, "type": "private"},
                    "from": {"id": 555, "is_bot": False, "first_name": "Rina", "last_name": "Akter", "username": "rina"},
                    "text": "Hello"}
        base_msg.update(message)
        import json

        return RawInbound(headers={"x-telegram-bot-api-secret-token": self.SECRET}, body=json.dumps({"update_id": 1, "message": base_msg}).encode())

    def test_only_the_right_secret_is_accepted(self):
        good = self.update()
        self.assertTrue(self.adapter.verify_inbound(good, self.inbox))
        for headers in ({}, {"X-Telegram-Bot-Api-Secret-Token": "wrong"}, {"X-Telegram-Bot-Api-Secret-Token": ""}):
            self.assertFalse(self.adapter.verify_inbound(RawInbound(headers=headers, body=good.body), self.inbox))
        self.assertFalse(self.adapter.verify_inbound(good, ref("Telegram")))  # no secret saved: never open
        self.assertFalse(self.adapter.verify_inbound(RawInbound(headers=good.headers, body=b"x" * 300000), self.inbox))

    def test_a_text_message_becomes_one_inbound_message(self):
        (m,) = self.adapter.parse_inbound(self.update(), self.inbox)
        self.assertEqual((m.channel, m.thread_ref, m.text, m.sender_name), ("Telegram", "555", "Hello", "Rina Akter"))
        self.assertEqual(m.external_id, "telegram:INBOX-1:555:7")  # qualified by the inbox: no clash across bots
        self.assertTrue(m.verified_identity)

    def test_other_updates_are_ignored_not_errors(self):
        for change in ({"text": None}, {"text": "  "}, {"chat": {"id": -100, "type": "group"}},
                       {"from": {"id": 1, "is_bot": True}}, {"message_id": True}):
            self.assertEqual(self.adapter.parse_inbound(self.update(**change), self.inbox), [], change)
        edited = RawInbound(headers={}, body=b'{"update_id":2,"edited_message":{}}')
        self.assertEqual(self.adapter.parse_inbound(edited, self.inbox), [])
        with self.assertRaises(ChannelError):
            self.adapter.parse_inbound(RawInbound(headers={}, body=b"not json"), self.inbox)

    def test_send_goes_to_the_chat_and_failures_are_plain(self):
        result = self.adapter.send(self.inbox, out("Hi Rina"))
        self.assertTrue(result.ok)
        self.assertEqual(self.sent, [("INBOX-1", "555", "Hi Rina")])
        from reckon_sales_agent.conversations.channels.telegram import TelegramSendError

        def blocked(inbox, chat, text):
            raise TelegramSendError("This customer has blocked the bot.", retryable=False)

        r = TelegramAdapter(sender=blocked, context=lambda m: {"thread_ref": "555"}).send(self.inbox, out())
        self.assertEqual((r.ok, r.retryable), (False, False))
        none = TelegramAdapter(sender=blocked, context=lambda m: {"thread_ref": ""}).send(self.inbox, out())
        self.assertFalse(none.ok)
        bad = TelegramAdapter(sender=blocked, context=lambda m: {"thread_ref": "../x"}).send(self.inbox, out())
        self.assertFalse(bad.ok)

    def test_health_and_no_reply_window(self):
        self.assertTrue(self.adapter.health(self.inbox).ok)
        self.assertFalse(self.adapter.health(ref("Telegram")).ok)
        self.assertTrue(self.adapter.can_reply(conversation("Telegram"), NOW).open)


class TelegramProviderTests(unittest.TestCase):
    TOKEN = "123456789:" + "A" * 35

    def call(self, status, body):
        from unittest import mock

        from reckon_sales_agent.providers import telegram as channels

        class Reply:
            status_code = status

            def json(self):
                return body

        with mock.patch("requests.post", return_value=Reply()):
            return channels.call(self.TOKEN, "sendMessage", {})

    def test_results_and_plain_failures(self):
        from reckon_sales_agent.providers.telegram import TelegramUnavailable as ChannelUnavailable

        self.assertEqual(self.call(200, {"ok": True, "result": {"message_id": 3}}), {"message_id": 3})
        with self.assertRaises(ChannelUnavailable) as limited:
            self.call(429, {"ok": False, "parameters": {"retry_after": 12}})
        self.assertEqual((limited.exception.retry_after, limited.exception.retryable), (12, True))
        for status, retryable in ((403, False), (401, False), (400, False), (502, True)):
            with self.assertRaises(ChannelUnavailable) as ctx:
                self.call(status, {})
            self.assertEqual(ctx.exception.retryable, retryable, status)
            self.assertNotIn(self.TOKEN, str(ctx.exception))

    def test_a_network_error_never_carries_the_token_address(self):
        from unittest import mock

        import requests

        from reckon_sales_agent.providers import telegram as channels

        with mock.patch("requests.post", side_effect=requests.ConnectionError(f"https://api.telegram.org/bot{self.TOKEN}/x")):
            with self.assertRaises(channels.TelegramUnavailable) as ctx:
                channels.call(self.TOKEN, "sendMessage", {})
        self.assertNotIn(self.TOKEN, str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)

    def test_a_bad_token_or_method_never_leaves_the_machine(self):
        from reckon_sales_agent.providers import telegram as channels

        for token, method in (("bad", "sendMessage"), (self.TOKEN, "../x")):
            with self.assertRaises(channels.TelegramUnavailable):
                channels.call(token, method, {})


class WebAdapterTests(unittest.TestCase):
    def test_send_confirms_and_rejects_empty(self):
        adapter = WebAdapter()
        self.assertTrue(adapter.send(ref("Website"), out()).ok)
        self.assertFalse(adapter.send(ref("Website"), out(text="")).ok)

    def test_health_needs_an_allowed_website(self):
        adapter = WebAdapter()
        self.assertFalse(adapter.health(ref("Website", allowed_origins="")).ok)
        self.assertTrue(adapter.health(ref("Website", allowed_origins="https://a.com")).ok)
        self.assertFalse(adapter.health(ref("Website", allowed_origins="https://a.com", enabled=0)).ok)

    def test_parse_requires_a_token_for_this_inbox(self):
        from conv_widget_fakes import site_key

        from reckon_sales_agent.conversations.widget import session as sessions
        sessions.set_key_provider(site_key)
        self.addCleanup(sessions.set_key_provider, None)
        adapter = WebAdapter()
        token = sessions.issue_token("INBOX-1", "s" * 32, NOW)
        body = json.dumps({"token": token, "text": " hi ", "client_id": "client-0001"}).encode()
        parsed = adapter.parse_inbound(RawInbound(headers={}, body=body, received_at=NOW), ref("Website"))
        self.assertEqual((parsed[0].text, parsed[0].thread_ref, parsed[0].channel), ("hi", "s" * 32, "Website"))
        self.assertTrue(adapter.verify_inbound(RawInbound(headers={}, body=body, received_at=NOW), ref("Website")))
        other = InboxRef(company="Company A", name="INBOX-2", channel_type="Website")
        self.assertFalse(adapter.verify_inbound(RawInbound(headers={}, body=body, received_at=NOW), other))
        for bad in (b"not json", b"[]", json.dumps({"token": "x", "text": "hi"}).encode()):
            with self.assertRaises((ChannelError, InvalidToken)):
                adapter.parse_inbound(RawInbound(headers={}, body=bad, received_at=NOW), ref("Website"))


def meta_body(text="Price for 100 units?", object_="page", mid="m_1", account="PAGE1", sender="PSID9"):
    return json.dumps({"object": object_, "entry": [{"id": account, "messaging": [{
        "sender": {"id": sender}, "recipient": {"id": account}, "timestamp": 1792000000000,
        "message": {"mid": mid, "text": text}}]}]}).encode()


def meta_signature(body, secret=SECRET):
    import hashlib
    import hmac
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class MetaAdapterTests(unittest.TestCase):
    def adapter(self, channel="Messenger", sender=None):
        self.sent = []

        def fake_sender(company, account, ch, recipient, text):
            self.sent.append((company, account, ch, recipient, text))
            return "mid.out.1"
        return MetaAdapter(channel, secret_provider=lambda: SECRET, sender=sender or fake_sender,
                           context=lambda m: {"thread_ref": "PSID9"})

    def test_signature_is_the_same_as_the_live_webhook(self):
        adapter, body = self.adapter(), meta_body()
        good = RawInbound(headers={"X-Hub-Signature-256": meta_signature(body)}, body=body)
        self.assertTrue(adapter.verify_inbound(good, ref("Messenger")))
        for headers in ({}, {"X-Hub-Signature-256": meta_signature(body, "wrong")}, {"x-hub-signature-256": "sha256=00"}):
            self.assertFalse(adapter.verify_inbound(RawInbound(headers=headers, body=body), ref("Messenger")))
        self.assertTrue(adapter.verify_inbound(RawInbound(headers={"x-hub-signature-256": meta_signature(body)}, body=body), ref("Messenger")))
        no_secret = MetaAdapter("Messenger", secret_provider=lambda: "", sender=lambda *a: "")
        self.assertFalse(no_secret.verify_inbound(good, ref("Messenger")))  # no app secret set: refuse everything

    def test_parse_gives_typed_messages_for_this_channel_and_page_only(self):
        adapter = self.adapter()
        parsed = adapter.parse_inbound(RawInbound(headers={}, body=meta_body(), received_at=NOW), ref("Messenger", external_ref="PAGE1"))
        self.assertEqual((parsed[0].channel, parsed[0].thread_ref, parsed[0].external_id, parsed[0].verified_identity),
                         ("Messenger", "PSID9", "meta:m_1", True))
        self.assertEqual(adapter.parse_inbound(RawInbound(headers={}, body=meta_body(), received_at=NOW),
                                               ref("Messenger", external_ref="OTHERPAGE")), [])
        insta = self.adapter("Instagram")
        self.assertEqual(insta.parse_inbound(RawInbound(headers={}, body=meta_body(), received_at=NOW), ref("Instagram")), [])
        got = insta.parse_inbound(RawInbound(headers={}, body=meta_body(object_="instagram"), received_at=NOW), ref("Instagram"))
        self.assertEqual(got[0].channel, "Instagram")

    def test_echoes_and_bad_bodies(self):
        adapter = self.adapter()
        echo = json.dumps({"object": "page", "entry": [{"id": "PAGE1", "messaging": [{
            "sender": {"id": "PAGE1"}, "recipient": {"id": "U"}, "message": {"mid": "m", "text": "x", "is_echo": True}}]}]}).encode()
        self.assertEqual(adapter.parse_inbound(RawInbound(headers={}, body=echo), ref("Messenger")), [])
        for bad in (b"nope", b"[]"):
            with self.assertRaises(ChannelError):
                adapter.parse_inbound(RawInbound(headers={}, body=bad), ref("Messenger"))

    def test_send_uses_the_companys_own_account(self):
        adapter = self.adapter()
        result = adapter.send(ref("Messenger", social_account="ACC-1"), out())
        self.assertTrue(result.ok)
        self.assertEqual(self.sent[0][:4], ("Company A", "ACC-1", "Messenger", "PSID9"))

    def test_send_failures_are_plain_and_retryable(self):
        def failing(*args):
            raise ChannelError("Messenger refused the reply: token expired.")
        result = self.adapter(sender=failing).send(ref("Messenger"), out())
        self.assertFalse(result.ok)
        self.assertTrue(result.retryable)
        self.assertNotIn("Traceback", result.error)

    def test_window_and_health(self):
        adapter = self.adapter()
        self.assertTrue(adapter.can_reply(conversation("Messenger", NOW - timedelta(hours=2)), NOW).open)
        closed = adapter.can_reply(conversation("Messenger", NOW - timedelta(hours=30)), NOW)
        self.assertFalse(closed.open)
        self.assertIn("template", closed.reason)
        self.assertFalse(adapter.health(ref("Messenger")).ok)
        self.assertTrue(adapter.health(ref("Messenger", social_account="A")).ok)
        with self.assertRaises(ChannelError):
            MetaAdapter("WhatsApp")


class WhatsAppAdapterTests(unittest.TestCase):
    class Doc(dict):
        name = "WAM-1"

        def get(self, key, default=None):
            return dict.get(self, key, default)

    def adapter(self, sender=None):
        self.sent = []

        def fake(company, recipient, text, template):
            self.sent.append((company, recipient, text, template))
            return "wamid.1"
        return WhatsAppAdapter(sender=sender or fake, context=lambda m: {"thread_ref": "8801700000000"})

    def test_inbound_from_the_provider_app_record(self):
        doc = self.Doc({"from": "+880 1700-000000", "message": "দাম কত?", "profile_name": "Karim", "message_id": "wamid.X"})
        raw = inbound_from_doc(doc, "INBOX-1")
        adapter = self.adapter()
        self.assertTrue(adapter.verify_inbound(raw, ref("WhatsApp")))
        parsed = adapter.parse_inbound(raw, ref("WhatsApp"))[0]
        self.assertEqual((parsed.thread_ref, parsed.sender_phone, parsed.external_id, parsed.verified_identity),
                         ("+8801700000000", "+8801700000000", "wa:wamid.X", True))
        self.assertEqual(parsed.text, "দাম কত?")

    def test_anything_else_is_not_trusted(self):
        adapter = self.adapter()
        raw = RawInbound(headers={}, body=json.dumps({"from": "1", "message": "hi"}).encode())
        self.assertFalse(adapter.verify_inbound(raw, ref("WhatsApp")))
        with self.assertRaises(ChannelError):
            adapter.parse_inbound(raw, ref("WhatsApp"))
        self.assertFalse(adapter.verify_inbound(RawInbound(headers={}, body=b"junk"), ref("WhatsApp")))

    def test_send_text_and_template(self):
        adapter = self.adapter()
        self.assertTrue(adapter.send(ref("WhatsApp"), out(template="order_update")).ok)
        self.assertEqual(self.sent[0], ("Company A", "8801700000000", "Thanks for writing", "order_update"))

    def test_provider_refusal_is_plain_and_final(self):
        def refuse(*args):
            raise ChannelError("Install the frappe_whatsapp app to send WhatsApp messages.")
        result = self.adapter(sender=refuse).send(ref("WhatsApp"), out())
        self.assertEqual((result.ok, result.retryable), (False, False))
        self.assertIn("frappe_whatsapp", result.error)

    def test_window(self):
        adapter = self.adapter()
        self.assertTrue(adapter.can_reply(conversation("WhatsApp", NOW - timedelta(hours=1)), NOW).open)
        closed = adapter.can_reply(conversation("WhatsApp", NOW - timedelta(hours=26)), NOW)
        self.assertTrue(closed.needs_template)


class FakeContractTests(unittest.TestCase):
    """The shared fake follows the same contract the real adapters do, so tests built on it are honest."""

    def test_fake_matches_adapter_shape(self):
        fake = FakeChannelAdapter("WhatsApp", window_hours=24)
        self.assertTrue(fake.send(ref("WhatsApp"), out()).ok)
        fake.fail_next = SendResult(ok=False, external_id=None, error="down", retryable=True)
        self.assertTrue(fake.send(ref("WhatsApp"), out()).retryable)


if __name__ == "__main__":
    unittest.main()


class WhatsAppOnePathTests(unittest.TestCase):
    """WA1: one live path. The adapter and the live hook (campaigns.engine.handle_whatsapp) must agree on every id."""

    def test_phone_spellings_all_make_the_same_contact_and_thread(self):
        from reckon_sales_agent.conversations.channels.whatsapp import canonical_phone

        spellings = ("+8801700000000", "8801700000000", "01700-000000", "+880 1700 000000", "008801700000000")
        self.assertEqual({canonical_phone(s) for s in spellings}, {"+8801700000000"})

    def test_the_external_id_has_the_live_hooks_format_and_prefers_metas_id(self):
        from reckon_sales_agent.conversations.channels.whatsapp import external_id

        self.assertEqual(external_id("wamid.A", "WAM-1"), "wa:wamid.A")
        self.assertEqual(external_id(None, "WAM-1"), "wa:WAM-1")
        engine = (Path(__file__).parents[1] / "reckon_sales_agent/campaigns/engine.py").read_text(encoding="utf-8")
        self.assertIn('f"wa:{doc.get(\'message_id\') or doc.name}"[:140]', engine)

    def test_outgoing_records_and_echoes_never_enter_the_inbox(self):
        from reckon_sales_agent.conversations.channels.whatsapp import is_customer_message

        self.assertTrue(is_customer_message({"type": "Incoming", "from": "+8801700000000", "message": "hi"}))
        self.assertFalse(is_customer_message({"type": "Outgoing", "from": "+8801700000000", "message": "hi"}))
        self.assertFalse(is_customer_message({"type": "Incoming", "from": "01711-111111", "message": "hi"},
                                             own_numbers=["+8801711111111"]))  # Meta's echo of our own number
        self.assertFalse(is_customer_message({"type": "Incoming", "from": "", "message": "hi"}))
        self.assertFalse(is_customer_message({"type": "Incoming", "from": "+8801700000000", "message": "  "}))

    def test_the_adapter_returns_nothing_for_an_outgoing_record(self):
        class Doc(dict):
            name = "WAM-2"

        raw = inbound_from_doc(Doc({"type": "Outgoing", "from": "+8801700000000", "message": "we wrote", "message_id": "w1"}), "I")
        self.assertEqual(WhatsAppAdapter().parse_inbound(raw, ref("WhatsApp")), [])

    def test_the_same_message_twice_has_one_id(self):
        class Doc(dict):
            name = "WAM-3"

        a = WhatsAppAdapter().parse_inbound(inbound_from_doc(Doc({"from": "8801700000000", "message": "a", "message_id": "w"}), "I"), ref("WhatsApp"))
        b = WhatsAppAdapter().parse_inbound(inbound_from_doc(Doc({"from": "+8801700000000", "message": "a", "message_id": "w"}), "I"), ref("WhatsApp"))
        self.assertEqual((a[0].external_id, a[0].thread_ref), (b[0].external_id, b[0].thread_ref))

    def test_the_webhook_signature_is_checked_on_the_raw_body(self):
        import hashlib
        import hmac

        from reckon_sales_agent.conversations.channels.whatsapp import verify_webhook_signature

        body = b'{"entry":[{"changes":[]}]}'
        good = "sha256=" + hmac.new(b"app-secret", body, hashlib.sha256).hexdigest()
        self.assertTrue(verify_webhook_signature("app-secret", body, good))
        for bad in (None, "", "sha256=00", good.replace("sha256=", "")):
            self.assertFalse(verify_webhook_signature("app-secret", body, bad))
        self.assertFalse(verify_webhook_signature("other", body, good))
        self.assertFalse(verify_webhook_signature("", body, good))
        self.assertFalse(verify_webhook_signature("app-secret", body + b" ", good))  # re-serialised body fails

    def test_the_health_text_is_plain_for_an_inbox_made_by_the_first_message(self):
        made_by_hook = ref("WhatsApp", external_ref="WA Account 1")
        self.assertTrue(WhatsAppAdapter().health(made_by_hook).ok)
        empty = WhatsAppAdapter().health(ref("WhatsApp"))
        self.assertFalse(empty.ok)
        self.assertIn("Choose the WhatsApp number", empty.detail)

    def test_the_inbox_is_made_once_for_a_chosen_account(self):
        from reckon_sales_agent.conversations.channels.whatsapp import inbox_needed

        self.assertTrue(inbox_needed("WA Account 1", []))
        self.assertFalse(inbox_needed("WA Account 1", ["CONV-INBOX-1"]))
        self.assertFalse(inbox_needed("", []))
        self.assertFalse(inbox_needed(None, []))

    def test_the_endpoint_is_manager_only_rate_limited_and_takes_no_company(self):
        src = (Path(__file__).parents[1] / "reckon_sales_agent/api_v1_conversations_inboxes.py").read_text(encoding="utf-8")
        body = src.split("def ensure_whatsapp_inbox()", 1)[1].split("@frappe.whitelist", 1)[0]
        self.assertIn("_manager()", body)
        self.assertIn("current_company()", body)
        self.assertIn("@rate_limit", src.split("def ensure_whatsapp_inbox()", 1)[0][-120:])


class WhatsAppSharedAccountAndInboxTests(unittest.TestCase):
    APP = Path(__file__).parents[1] / "reckon_sales_agent"

    def read(self, rel):
        return (self.APP / rel).read_text(encoding="utf-8")

    def test_the_company_comes_from_the_account_setting_and_never_from_a_guess(self):
        from reckon_sales_agent.conversations.channels.whatsapp import resolve_company

        self.assertEqual(resolve_company("Default WhatsApp - RTL", ["Company A"]), "Company A")
        self.assertEqual(resolve_company("Default WhatsApp - RTL", ["Company A", "Company A"]), "Company A")
        self.assertIsNone(resolve_company("Default WhatsApp - RTL", []))                    # nobody uses it: not filed
        self.assertIsNone(resolve_company("Default WhatsApp - RTL", ["Company A", "Company B"]))  # shared: ambiguous
        self.assertIsNone(resolve_company("", ["Company A"]))

    def test_the_live_hook_reads_the_company_from_the_settings_only(self):
        engine = self.read("campaigns/engine.py")
        body = engine.split("def handle_whatsapp(", 1)[1].split("\ndef ", 1)[0]
        self.assertTrue("_account_company(doc.get(\"whatsapp_account\"))" in body or "wa_routing.company_for_doc(doc)" in body)
        self.assertNotIn("frappe.form_dict", body)
        self.assertNotIn("frappe.local.request", body)

    def test_the_old_path_and_the_new_thread_are_one_record(self):
        chat = self.read("agents/chat.py")
        receive = chat.split("def receive_chat(", 1)[1].split("\ndef ", 1)[0]
        self.assertIn("intake.receive_message(", receive)                      # the one entry for every channel
        self.assertIn('INBOX_CHANNEL.get(channel, "Website")', receive)
        self.assertIn('"WhatsApp": "WhatsApp"', chat)                          # a WhatsApp message lands in a WhatsApp inbox
        get_conv = self.read("api_v1_conversations.py").split("def get_conversation(", 1)[1].split("\ndef ", 1)[0]
        self.assertIn("service.get(c.company, conv_id)", get_conv)             # the thread loads the same Sales Conversation
        intake = self.read("conversations/intake.py")
        self.assertIn("service.find_or_open(company, inbound.inbox, prospect, thread, inbound.channel", intake)

    def test_the_inbox_filter_finds_a_whatsapp_inbox_by_channel(self):
        from reckon_sales_agent.conversations import service

        self.assertIn("WhatsApp", service.CHANNELS)
        self.assertEqual(service.validate_filters({"channel": "WhatsApp"}).channel, ("WhatsApp",))
        source = self.read("conversations/service.py")
        self.assertIn('filters={"company": company, "channel_type": ["in", list(filters.channel)]}', source)

    def test_the_inbox_list_shows_every_inbox_of_the_company_with_its_health(self):
        body = self.read("api_v1_conversations_inboxes.py").split("def list_inboxes()", 1)[1].split("@frappe.whitelist", 1)[0]
        self.assertIn('filters={"company": company}', body)
        self.assertIn("_row(doc)", body)
        self.assertIn('"health": _health(doc)', self.read("api_v1_conversations_inboxes.py"))

    def test_one_whatsapp_inbox_per_company(self):
        source = self.read("conversations/intake.py")
        intake = source.split("def default_inbox(", 1)[1].split("\ndef ", 1)[0]
        made = source.split("def _new_inbox(", 1)[1].split("\ndef ", 1)[0]
        self.assertLess(made.index("service._company_lock(company)"), made.index(".insert("))  # two messages at once make one inbox
        self.assertIn("if rows:\n        return rows[0].name", intake)         # an existing inbox is always reused
        ensure = self.read("api_v1_conversations_inboxes.py").split("def ensure_whatsapp_inbox()", 1)[1].split("@frappe.whitelist", 1)[0]
        self.assertIn("inbox_needed(account, existing)", ensure)


class WhatsAppWebhookGuardTests(unittest.TestCase):
    BODY = b'{"entry":[{"changes":[{"value":{"messages":[{"id":"wamid.1"}]}}]}]}'

    def sign(self, secret, body=None):
        import hashlib
        import hmac

        return "sha256=" + hmac.new(secret.encode(), body or self.BODY, hashlib.sha256).hexdigest()

    def test_with_a_secret_a_good_signature_is_accepted_and_everything_else_is_rejected(self):
        from reckon_sales_agent.conversations.channels.whatsapp import (
            ACCEPT,
            REJECT,
            signature_decision,
        )

        self.assertEqual(signature_decision("s3cret", self.BODY, self.sign("s3cret")), ACCEPT)
        for bad in (None, "", "sha256=", "sha256=abc", self.sign("other"), self.sign("s3cret", b"{}"),
                    self.sign("s3cret").replace("sha256=", "sha1=")):
            self.assertEqual(signature_decision("s3cret", self.BODY, bad), REJECT, bad)

    def test_with_no_secret_the_request_goes_through_and_is_flagged(self):
        from reckon_sales_agent.conversations.channels.whatsapp import UNSET, signature_decision

        for empty in (None, ""):
            self.assertEqual(signature_decision(empty, self.BODY, None), UNSET)
            self.assertEqual(signature_decision(empty, self.BODY, self.sign("x")), UNSET)

    def test_the_hook_only_acts_on_a_post_to_the_webhook_path_and_never_logs_secrets(self):
        src = (Path(__file__).parents[1] / "reckon_sales_agent/conversations/channels/whatsapp.py").read_text(encoding="utf-8")
        body = src.split("def enforce_webhook_signature()", 1)[1].split("\ndef ", 1)[0]
        self.assertIn('request.method != "POST"', body)
        self.assertIn("WEBHOOK_PATH", body)
        self.assertIn("raise frappe.AuthenticationError", body)
        for line in (ln for ln in body.splitlines() if "log_error" in ln or "message=" in ln):
            for forbidden in ("secret)", "get_data", "header", "signature)"):
                self.assertNotIn(forbidden, line)

    def test_a_fake_request_is_rejected_and_a_fake_unrelated_request_is_ignored(self):
        import types

        from reckon_sales_agent.conversations.channels import whatsapp

        class Req:
            def __init__(self, method, path, header=None):
                self.method, self.path, self.headers = method, path, ({"X-Hub-Signature-256": header} if header else {})

            def get_data(self):
                return WhatsAppWebhookGuardTests.BODY

        errors = []
        frappe = types.SimpleNamespace(
            local=types.SimpleNamespace(request=None), AuthenticationError=type("AuthenticationError", (Exception,), {}),
            log_error=lambda **kw: errors.append(kw["title"]))
        platform = types.SimpleNamespace(get=lambda k: "set", get_password=lambda k, raise_exception=False: "s3cret")
        usage = types.SimpleNamespace(platform_settings=lambda: platform)
        saved = {k: sys.modules.get(k) for k in ("frappe", "reckon_sales_agent.usage")}
        sys.modules["frappe"], sys.modules["reckon_sales_agent.usage"] = frappe, usage
        try:
            frappe.local.request = Req("GET", whatsapp.WEBHOOK_PATH)
            whatsapp.enforce_webhook_signature()                        # a GET (Meta's handshake) is never touched
            frappe.local.request = Req("POST", "/api/method/other")
            whatsapp.enforce_webhook_signature()                        # another path is never touched
            frappe.local.request = Req("POST", whatsapp.WEBHOOK_PATH, self.sign("s3cret"))
            whatsapp.enforce_webhook_signature()                        # good signature passes
            self.assertEqual(errors, [])
            frappe.local.request = Req("POST", whatsapp.WEBHOOK_PATH)
            with self.assertRaises(frappe.AuthenticationError):
                whatsapp.enforce_webhook_signature()                    # missing signature with a secret: 401
            platform.get = lambda k: ""
            whatsapp.enforce_webhook_signature()                        # no secret: through, with a warning
            self.assertEqual(errors, ["WhatsApp webhook rejected", "WhatsApp webhook not verified"])
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def test_metas_get_verification_is_never_blocked_even_with_a_secret_and_no_signature(self):
        import types

        from reckon_sales_agent.conversations.channels import whatsapp

        logged = []
        request = types.SimpleNamespace(method="GET", path=whatsapp.WEBHOOK_PATH, headers={},
                                        args={"hub.mode": "subscribe", "hub.challenge": "123", "hub.verify_token": "t"},
                                        get_data=lambda: b"")
        frappe = types.SimpleNamespace(local=types.SimpleNamespace(request=request),
                                       AuthenticationError=type("AuthenticationError", (Exception,), {}),
                                       log_error=lambda **kw: logged.append(kw))
        platform = types.SimpleNamespace(get=lambda k: "set", get_password=lambda k, raise_exception=False: "s3cret")
        saved = {k: sys.modules.get(k) for k in ("frappe", "reckon_sales_agent.usage")}
        sys.modules["frappe"] = frappe
        sys.modules["reckon_sales_agent.usage"] = types.SimpleNamespace(platform_settings=lambda: platform)
        try:
            for path in (whatsapp.WEBHOOK_PATH, whatsapp.WEBHOOK_PATH + "/"):
                request.path = path
                whatsapp.enforce_webhook_signature()   # must return without raising
            self.assertEqual(logged, [])
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
