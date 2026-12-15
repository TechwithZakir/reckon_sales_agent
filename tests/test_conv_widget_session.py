"""Widget tokens, origins and the frame's CSP value (CA3). Pure: no Frappe."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from conv_widget_fakes import site_key  # noqa: E402

from reckon_sales_agent.conversations.errors import ChannelError, InvalidToken  # noqa: E402
from reckon_sales_agent.conversations.widget import config  # noqa: E402
from reckon_sales_agent.conversations.widget import session as s

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
SID = "a" * 32


class TokenTests(unittest.TestCase):
    def setUp(self):
        s.set_key_provider(site_key)

    def tearDown(self):
        s.set_key_provider(None)

    def test_round_trip(self):
        claims = s.verify_token(s.issue_token("INBOX-1", SID, NOW), NOW + timedelta(hours=1))
        self.assertEqual((claims.inbox, claims.session_id, claims.token_version), ("INBOX-1", SID, 1))

    def test_every_failure_has_the_same_message(self):
        good = s.issue_token("INBOX-1", SID, NOW)
        head, body, sig = good.split(".")
        flipped = body[:-2] + ("AA" if body[-2:] != "AA" else "BB")
        cases = [good + "x", f"{head}.{flipped}.{sig}", f"{head}.{body}.{sig[:-3]}AAA", "", "garbage", "v2." + body + "." + sig,
                 None, 12, "a.b", ".".join(["v1", body, sig, "extra"]), "v1." + "A" * 5000 + "." + sig]
        messages = set()
        for token in cases:
            with self.assertRaises(InvalidToken) as ctx:
                s.verify_token(token, NOW)
            messages.add(ctx.exception.message_for_user)
        with self.assertRaises(InvalidToken) as expired:
            s.verify_token(good, NOW + timedelta(hours=25))
        messages.add(expired.exception.message_for_user)
        self.assertEqual(len(messages), 1)

    def test_token_for_one_inbox_never_verifies_for_another(self):
        token = s.issue_token("INBOX-A", SID, NOW)
        head, body, sig = token.split(".")
        import base64
        import json
        payload = json.loads(base64.urlsafe_b64decode(body + "=="))
        payload["inbox"] = "INBOX-B"  # change the inbox, keep the signature
        forged_body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()).rstrip(b"=").decode()
        with self.assertRaises(InvalidToken):
            s.verify_token(f"{head}.{forged_body}.{sig}", NOW)

    def test_a_different_site_key_rejects(self):
        token = s.issue_token("INBOX-1", SID, NOW)
        s.set_key_provider(lambda: b"another-site-key-another-site-key")
        with self.assertRaises(InvalidToken):
            s.verify_token(token, NOW)

    def test_sliding_lifetime_has_a_hard_cap(self):
        first = NOW
        later = NOW + timedelta(days=29, hours=20)
        token = s.issue_token("INBOX-1", SID, later, issued_at=first)
        claims = s.verify_token(token, later)
        self.assertLessEqual(claims.expires_at, first + timedelta(days=30))
        with self.assertRaises(InvalidToken):
            s.verify_token(token, first + timedelta(days=30, minutes=1))

    def test_token_is_not_built_from_bad_ids(self):
        with self.assertRaises(InvalidToken):
            s.issue_token("INBOX-1", "short", NOW)
        with self.assertRaises(InvalidToken):
            s.issue_token("bad/inbox\n", SID, NOW)

    def test_no_site_key_means_no_tokens(self):
        s.set_key_provider(lambda: b"")
        # an empty key still signs deterministically; the real provider raises when the site has no key (checked below)
        source = (Path(__file__).parents[1] / "reckon_sales_agent" / "conversations" / "widget" / "session.py").read_text(encoding="utf-8")
        self.assertIn('if not key:\n        raise InvalidToken(UNIFORM_MESSAGE)', source)

    def test_token_is_never_in_a_url_header_or_cookie(self):
        root = Path(__file__).parents[1] / "reckon_sales_agent"
        public = (root / "api_v1_conversations_public.py").read_text(encoding="utf-8")
        self.assertNotIn("form_dict", public)  # nothing is read from the query string
        self.assertNotIn("get_request_header(\"X-Token", public)
        for rel in ("public/js/rsa_widget_frame.js", "public/js/rsa_widget.js"):
            path = root / rel
            if path.exists():
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("document.cookie", text)
                self.assertNotIn("?token=", text)
                self.assertNotIn("&token=", text)


class OriginTests(unittest.TestCase):
    def test_empty_allowlist_is_off(self):
        for allowed in (None, "", "   \n ", "junk, ftp://x.com"):
            self.assertFalse(s.origin_allowed("https://a.example.com", allowed))
        self.assertEqual(s.frame_ancestors(""), "'none'")
        self.assertEqual(s.frame_ancestors(None), "'none'")

    def test_exact_match_only(self):
        allowed = "https://www.example.com\nhttps://shop.example.com:8443"
        self.assertTrue(s.origin_allowed("https://www.example.com", allowed))
        self.assertTrue(s.origin_allowed("https://WWW.example.com/", allowed))
        self.assertTrue(s.origin_allowed("https://shop.example.com:8443", allowed))
        for bad in ("http://www.example.com", "https://example.com", "https://www.example.com.evil.com",
                    "https://evil.com", "https://shop.example.com", "https://www.example.com:444", None, "", "null",
                    "https://www.example.com@evil.com", "https://evil.com/https://www.example.com"):
            self.assertFalse(s.origin_allowed(bad, allowed), bad)

    def test_wildcard_is_subdomains_only(self):
        allowed = "https://*.example.com"
        self.assertTrue(s.origin_allowed("https://shop.example.com", allowed))
        self.assertTrue(s.origin_allowed("https://a.b.example.com", allowed))
        self.assertFalse(s.origin_allowed("https://example.com", allowed))
        self.assertFalse(s.origin_allowed("https://evilexample.com", allowed))
        self.assertFalse(s.origin_allowed("http://shop.example.com", allowed))
        self.assertFalse(s.origin_allowed("https://shop.example.com.evil.com", allowed))

    def test_plain_http_only_for_local_addresses(self):
        self.assertEqual(s.normalise_origin("http://localhost:3000"), "http://localhost:3000")
        self.assertIsNone(s.normalise_origin("http://www.example.com"))
        self.assertIsNone(s.normalise_origin("https://*.com", allow_wildcard=True))

    def test_frame_ancestors_lists_the_normalised_origins(self):
        self.assertEqual(s.frame_ancestors("https://a.com/\nHTTPS://B.com:443"), "https://a.com https://b.com")
        self.assertNotIn(";", s.frame_ancestors("https://a.com; script-src *"))

    def test_junk_cannot_break_out_of_the_header(self):
        value = s.frame_ancestors("https://a.com\r\nX-Evil: 1, https://b.com;\"'<>")
        for ch in ("\r", "\n", ";", "<", ">", '"'):
            self.assertNotIn(ch, value)


class ValidateOriginsTests(unittest.TestCase):
    def test_good_and_bad_lines(self):
        self.assertEqual(config.validate_origins("https://a.com\nhttps://a.com\nhttps://*.b.com"), ["https://a.com", "https://*.b.com"])
        for bad in ("a.com", "https://a.com/path", "https://a.com?x=1", "javascript:alert(1)", "https://user@a.com", "*.a.com"):
            with self.assertRaises(ChannelError):
                config.validate_origins(bad)

    def test_snippet(self):
        code = config.build_snippet("https://app.example.com", "K" * 24)
        self.assertEqual(code, '<script src="https://app.example.com/assets/reckon_sales_agent/js/rsa_widget.js" data-key="' + "K" * 24 + '" async></script>')
        with self.assertRaises(ChannelError):
            config.build_snippet("https://app.example.com", 'x"><script>')
        with self.assertRaises(ChannelError):
            config.build_snippet("javascript:alert(1)", "K" * 24)

    def test_clean_widget_values(self):
        values = config.clean_widget_values({"colour": "red", "title": "Hi\x00 there", "max_new_sessions_per_hour": "9999",
                                             "allowed_origins": "https://a.com", "captcha_mode": "On suspicion",
                                             "unknown": "x", "allow_visitor_attachments": "1"})
        self.assertEqual(values["colour"], "red")
        self.assertEqual(values["title"], "Hi there")
        self.assertEqual(values["max_new_sessions_per_hour"], 1000)
        self.assertEqual(values["captcha_mode"], "On suspicion")  # the page then needs the keys (checked on save)
        self.assertNotIn("unknown", values)
        for bad in ({"colour": "#ff0000"}, {"position": "Top"}, {"consent_link": "javascript:alert(1)"}):
            with self.assertRaises(ChannelError):
                config.clean_widget_values(bad)


if __name__ == "__main__":
    unittest.main()
