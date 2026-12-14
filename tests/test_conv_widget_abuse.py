"""Spam score, rate limits, IP hashing and upload rules for the widget (CA3). Pure."""
import base64
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from conv_widget_fakes import site_key  # noqa: E402

from reckon_sales_agent.conversations.errors import ChannelError  # noqa: E402
from reckon_sales_agent.conversations.widget import abuse, uploads  # noqa: E402
from reckon_sales_agent.conversations.widget import session as sessions

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
PDF = b"%PDF-1.7\n" + b"x" * 40
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 20


class SpamTests(unittest.TestCase):
    def test_normal_questions_are_clean(self):
        for text in ("Hi, what is the price for 100 units?", "আপনাদের ডেলিভারি কতদিনে হয়?", "Do you ship to Chattogram?"):
            self.assertLess(abuse.spam_score(text, [], {"typing_ms": 5000}), 0.3, text)

    def test_honeypot_is_certain_spam(self):
        self.assertEqual(abuse.spam_score("hello", [], {"honeypot": "http://x"}), 1.0)

    def test_links_phrases_and_repeats_raise_the_score(self):
        spam = "FREE MONEY click here http://a.com http://b.com http://c.com"
        self.assertGreaterEqual(abuse.spam_score(spam, [], {}), abuse.SPAM_BLOCK)
        once = abuse.spam_score("Buy now cheap watches", [], {})
        again = abuse.spam_score("Buy now cheap watches", ["buy now cheap watches"] * 3, {})
        self.assertGreater(again, once)
        self.assertGreaterEqual(again, abuse.SPAM_HIDE)

    def test_bots_that_type_instantly_or_flood_are_scored(self):
        score = abuse.spam_score("This is a long message sent by a script instantly", [],
                                 {"typing_ms": 5, "seconds_since_last": 0.2, "messages_last_minute": 30})
        self.assertGreaterEqual(score, abuse.SPAM_HIDE)

    def test_score_is_bounded_and_verdicts(self):
        self.assertLessEqual(abuse.spam_score("x" * 3000 + " http://a.com" * 20, ["x"] * 10, {"honeypot": ""}), 1.0)
        self.assertEqual(abuse.spam_verdict(0.1), "ok")
        self.assertEqual(abuse.spam_verdict(0.7), "hide")
        self.assertEqual(abuse.spam_verdict(0.9), "block")


class LimitTests(unittest.TestCase):
    def setUp(self):
        sessions.set_key_provider(site_key)
        self.t = [NOW.timestamp()]
        abuse.set_backend(abuse.MemoryCounters(lambda: self.t[0]))

    def tearDown(self):
        sessions.set_key_provider(None)
        abuse.set_backend(None)

    def test_per_ip_cap_blocks_and_says_when_to_retry(self):
        results = [abuse.allow_request("C", "I", None, "iphash", "open", NOW) for _ in range(25)]
        self.assertTrue(all(ok for ok, _ in results[:20]))
        ok, retry = results[20]
        self.assertFalse(ok)
        self.assertTrue(0 < retry <= 3600)

    def test_per_session_cap(self):
        limits = {"send": {"session": 5}}
        out = [abuse.allow_request("C", "I", "S" * 32, f"ip{i}", "send", NOW, limits)[0] for i in range(8)]
        self.assertEqual(out, [True] * 5 + [False] * 3)  # different IPs, one session: the session cap holds

    def test_per_company_cap_from_widget_config(self):
        limits = abuse.limits_from_config({"max_new_sessions_per_hour": 3, "max_messages_per_session_per_hour": 0})
        out = [abuse.allow_request("C", "I", None, f"ip{i}", "open", NOW, limits)[0] for i in range(6)]
        self.assertEqual(out, [True] * 3 + [False] * 3)  # many IPs, one Company

    def test_companies_do_not_share_counters(self):
        limits = {"open": {"company": 2}}
        for _ in range(5):
            abuse.allow_request("A", "IA", None, "ip", "open", NOW, limits)
        self.assertTrue(abuse.allow_request("B", "IB", None, "other-ip", "open", NOW, limits)[0])

    def test_a_config_cannot_raise_the_ip_cap(self):
        out = [abuse.allow_request("C", "I", None, "ip", "open", NOW, {"open": {"ip": 100000}})[0] for _ in range(25)]
        self.assertFalse(all(out))

    def test_window_resets(self):
        for _ in range(21):
            abuse.allow_request("C", "I", None, "ip", "open", NOW)
        later = NOW + timedelta(hours=1, seconds=5)
        self.t[0] = later.timestamp()
        self.assertTrue(abuse.allow_request("C", "I", None, "ip", "open", later)[0])

    def test_unknown_kind_is_refused(self):
        self.assertFalse(abuse.allow_request("C", "I", None, "ip", "made-up", NOW)[0])

    def test_ip_hash_is_salted_daily_and_not_the_ip(self):
        a, b = abuse.hash_ip("203.0.113.9", "2026-12-14"), abuse.hash_ip("203.0.113.9", "2026-12-15")
        self.assertNotEqual(a, b)
        self.assertEqual(a, abuse.hash_ip("203.0.113.9", "2026-12-14"))
        self.assertNotIn("203", a)
        self.assertEqual(len(a), 32)


class UploadTests(unittest.TestCase):
    def test_allowed_files(self):
        self.assertEqual(uploads.check_upload("photo.PNG", "image/png", PNG), ("photo.PNG", "image/png"))
        self.assertEqual(uploads.check_upload("a.jpg", "image/jpeg", JPG)[1], "image/jpeg")
        self.assertEqual(uploads.check_upload("a.webp", "image/webp", WEBP)[1], "image/webp")
        self.assertEqual(uploads.check_upload("invoice.pdf", "application/pdf", PDF)[1], "application/pdf")
        self.assertEqual(uploads.check_upload("note.txt", "text/plain", "হ্যালো hello".encode())[1], "text/plain")

    def test_attacks_are_refused(self):
        bad = [("a.php", "image/png", PNG), ("a.php.jpg", "image/jpeg", JPG), ("a.jpg.exe", "image/jpeg", JPG),
               ("a.svg", "image/svg+xml", b"<svg onload=alert(1)>"), ("a.html", "text/html", b"<html>"),
               ("a.png", "image/png", b"<html><script>alert(1)</script>"),  # wrong magic bytes
               ("a.pdf", "application/pdf", PNG), ("a.png", "image/png", PDF), ("a.txt", "text/plain", PNG),
               ("a.txt", "text/plain", b"<script>alert(1)</script>"), ("a.txt", "text/plain", b"\x00\x01\x02"),
               ("noext", "image/png", PNG), (".png", "image/png", PNG), ("a.png", "application/pdf", PNG),
               ("a.png", "image/png", b""), ("a.png", "image/png", PNG + b"0" * uploads.MAX_BYTES)]
        for name, mime, data in bad:
            with self.assertRaises(ChannelError, msg=name):
                uploads.check_upload(name, mime, data)

    def test_name_is_cleaned(self):
        self.assertEqual(uploads.clean_name("../../etc/passwd.txt"), "passwd.txt")
        self.assertEqual(uploads.clean_name("a\x00b<script>.png"), "a_b_script_.png")
        self.assertLessEqual(len(uploads.clean_name("x" * 500 + ".png")), 100)

    def test_base64_is_checked_before_decoding(self):
        self.assertEqual(uploads.decode_data(base64.b64encode(b"hello").decode()), b"hello")
        for bad in ("not base64!!", "A" * (uploads.MAX_BYTES * 2), 123):
            with self.assertRaises(ChannelError):
                uploads.decode_data(bad)


if __name__ == "__main__":
    unittest.main()
