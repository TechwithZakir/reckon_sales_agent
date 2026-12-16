"""CA1: customer survey rules (pure) and the guest answer."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.conversations import csat  # noqa: E402

NOW = datetime(2026, 12, 14, 12, 0)


def skip(**kw):
    base = dict(csat_enabled=True, state=None, consent_withdrawn=False, suppressed=False, blocked=False,
                kill_switch=False, channel="Website", last_inbound_at=NOW - timedelta(hours=1), now=NOW)
    base.update(kw)
    return csat.skip_reason(**base)


class SkipReason(unittest.TestCase):
    def test_sends_when_nothing_blocks(self):
        self.assertIsNone(skip())

    def test_each_reason_blocks(self):
        for kw in ({"csat_enabled": False}, {"state": "Requested"}, {"state": "Answered"}, {"consent_withdrawn": True},
                   {"suppressed": True}, {"blocked": True}, {"kill_switch": True}):
            self.assertIsNotNone(skip(**kw), kw)

    def test_reply_window_of_chat_apps(self):
        for channel in ("WhatsApp", "Messenger", "Instagram"):
            self.assertIsNone(skip(channel=channel, last_inbound_at=NOW - timedelta(hours=23)))
            self.assertIsNotNone(skip(channel=channel, last_inbound_at=NOW - timedelta(hours=25)))
            self.assertIsNotNone(skip(channel=channel, last_inbound_at=None))

    def test_email_and_website_have_no_window(self):
        self.assertIsNone(skip(channel="Email", last_inbound_at=NOW - timedelta(days=30)))
        self.assertIsNone(skip(channel="Website", last_inbound_at=None))


class Token(unittest.TestCase):
    def test_hash_is_stable_and_not_the_token(self):
        t = csat.new_token()
        self.assertEqual(csat.hash_token(t), csat.hash_token(t))
        self.assertNotEqual(csat.hash_token(t), t)
        self.assertEqual(len(csat.hash_token(t)), 64)
        self.assertNotEqual(csat.hash_token("a"), csat.hash_token("b"))

    def test_tokens_are_long_and_different(self):
        a, b = csat.new_token(), csat.new_token()
        self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(a), 30)

    def test_expiry_is_a_week(self):
        self.assertEqual(csat.EXPIRES, timedelta(days=7))


if __name__ == "__main__":
    unittest.main()


class LinkIsOpen(unittest.TestCase):
    def test_open_only_when_unanswered_and_not_expired(self):
        future, past = NOW + timedelta(days=1), NOW - timedelta(days=1)
        self.assertTrue(csat.link_is_open(None, future, NOW))
        self.assertFalse(csat.link_is_open(NOW, future, NOW))      # already answered
        self.assertFalse(csat.link_is_open(None, past, NOW))       # expired
        self.assertFalse(csat.link_is_open(None, None, NOW))       # unknown expiry counts as closed
