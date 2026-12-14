"""CA5 criterion 2: an attacker's view of the website widget, through the real guest endpoints (body reading, size checks,
response headers) and the real service code, on the in-memory widget world.

ABU-1 forged, truncated, expired, revoked and replayed tokens   ABU-2 origin spoof from a non-browser client
ABU-3 flood and spam                                            ABU-4 oversize, malformed JSON, wrong content type
ABU-5 header injection and control characters                   ABU-6 key enumeration, uniform answers
ABU-7 attachment attacks                                        ABU-8 answers leak nothing
"""
import base64
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_widget_fakes as WF  # noqa: E402
from conv_world import GuestHttp, known_finding  # noqa: E402

from reckon_sales_agent.conversations.widget import abuse, service, uploads  # noqa: E402
from reckon_sales_agent.conversations.widget import session as sessions  # noqa: E402

UNIFORM_401 = sessions.UNIFORM_MESSAGE


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


class Base(unittest.TestCase):
    def setUp(self):
        self.ww = WF.World()
        self.addCleanup(self.ww.close)
        self.http = GuestHttp(self.ww).__enter__()
        self.addCleanup(self.http.__exit__)
        self.cfg_a, self.box_a = self.ww.store.configs[WF.KEY_A]
        self.cfg_a["allow_visitor_attachments"] = 1
        self.box_a["allow_attachments"] = 1

    def start(self, key=WF.KEY_A, ip="ip1"):
        status, body, _h = self.http.call("widget_open", {"key": key, "page_url": "https://a.example.com/p"}, ip=ip)
        self.assertEqual(status, 200, body)
        return body["data"]["token"]

    def send(self, token, text="Hello there", client="c0000001", ip="ip1", **extra):
        return self.http.call("widget_send", {"token": token, "text": text, "client_id": client, **extra}, ip=ip)

    def received(self):
        return [m for _c, m in self.ww.received]


class Tokens(Base):
    def test_forged_truncated_and_junk_tokens_get_one_answer_and_store_nothing(self):
        good = self.start()
        head, body, sig = good.split(".")
        flipped = sig[:-2] + ("AA" if not sig.endswith("AA") else "BB")
        candidates = ["", "x", "v1", "v1..", "v1.a.b", good + "x", good[:-5], f"v2.{body}.{sig}", f"{head}.{body}.{flipped}",
                      f"{head}.{body}", "." * 3, "A" * 700, good.replace(".", ","), " " + good, "null", "{}",
                      "v1." + "e30" + "." + sig, "💥" * 20, "\x00" * 10]
        answers = set()
        for token in candidates:
            status, payload, _h = self.send(token)
            answers.add((status, payload["error"]))
            self.assertFalse(payload["ok"], token)
        self.assertEqual(answers, {(401, UNIFORM_401)}, answers)
        self.assertEqual(self.received(), [])

    @known_finding("F-CA5-02", "A token with junk characters appended still verifies (base64 decoding is not strict)")
    def test_a_token_with_junk_appended_is_refused(self):
        """session._unb64 uses ``base64.urlsafe_b64decode`` without validation, which silently drops characters outside the
        alphabet, so ``<token>\\n`` and ``<token>!!`` verify like the original. Harmless for secrecy (the token is a bearer
        secret) but it makes tokens non-canonical for any log or cache that keys on the string. Fix: in
        conversations/widget/session.py ``_unb64`` first ``re.fullmatch(r"[A-Za-z0-9_-]*", text)`` and raise otherwise."""
        token = self.start()
        for junk in ("\n", "!!", " ", "\t", "*"):
            status, payload, _h = self.send(token + junk, "hello there", "c0000001")
            self.assertEqual(status, 401, repr(junk))

    def test_a_token_signed_with_another_site_key_is_refused(self):
        token = self.start()
        sessions.set_key_provider(lambda: b"a-completely-different-site-key-xxxxxxxx")
        try:
            status, payload, _h = self.send(token)
        finally:
            sessions.set_key_provider(WF.site_key)
        self.assertEqual((status, payload["error"]), (401, UNIFORM_401))

    def test_an_expired_token_is_refused_and_the_page_can_start_over(self):
        token = self.start()
        self.ww.clock.advance(hours=25)
        status, payload, _h = self.send(token)
        self.assertEqual((status, payload["error"]), (401, UNIFORM_401))
        status, opened, _h = self.http.call("widget_open", {"key": WF.KEY_A, "token": token})
        self.assertEqual(status, 200)
        self.assertFalse(opened["data"]["resumed"])

    def test_a_token_past_the_thirty_day_cap_never_slides_forever(self):
        token = self.start()
        for _ in range(35):
            self.ww.clock.advance(hours=23)
            status, payload, _h = self.http.call("widget_poll", {"token": token})
            if status == 200 and payload["data"].get("token"):
                token = payload["data"]["token"]
        self.ww.clock.advance(days=2)
        status, payload, _h = self.http.call("widget_poll", {"token": token})
        self.assertEqual(status, 401)

    def test_a_revoked_session_stops_every_old_token(self):
        token = self.start()
        sid = sessions.verify_token(token, self.ww.clock.now).session_id
        self.ww.store.sessions[sid]["token_version"] = 2        # what revoke_session does
        for name, body in (("widget_send", {"token": token, "text": "hello there", "client_id": "c0000001"}),
                           ("widget_poll", {"token": token}), ("widget_seen", {"token": token, "up_to": "x"}),
                           ("widget_typing", {"token": token})):
            status, payload, _h = self.http.call(name, body)
            self.assertEqual((status, payload["error"]), (401, UNIFORM_401), name)

    def test_a_replayed_message_is_stored_once(self):
        token = self.start()
        first = self.send(token, "please call me back", "c0000007")
        again = self.send(token, "please call me back", "c0000007")
        self.assertTrue(first[1]["ok"] and again[1]["ok"])
        self.assertTrue(again[1]["data"]["duplicate"])
        self.assertEqual(len(self.received()), 1)

    @known_finding("F-CA5-01", "A trailing newline in client_id makes a replayed message look new (idempotency bypass)")
    def test_a_replayed_message_with_a_trailing_newline_is_the_same_message(self):
        """A visitor's retry must never open a second copy, whatever bytes the retry's id carries. web.CLIENT_ID ends
        with ``$``, which also matches before a final newline, so ``c0000007\\n`` passes and builds another external id.
        Fix: ``re.fullmatch`` (or ``\\Z``) for CLIENT_ID in conversations/channels/web.py."""
        token = self.start()
        self.send(token, "please call me back", "c0000007")
        self.ww.clock.advance(seconds=30)
        self.send(token, "please call me back", "c0000007\n")
        self.assertEqual(len(self.received()), 1)

    def test_a_replayed_message_in_another_session_is_a_new_message(self):
        a, b = self.start(), self.start(ip="ip2")
        self.send(a, "same words here", "c0000007")
        self.send(b, "same words here", "c0000007", ip="ip2")
        self.assertEqual(len(self.received()), 2)

    def test_a_used_upload_ticket_cannot_be_replayed(self):
        token = self.start()
        status, begun, _h = self.http.call("widget_attach_begin", {"token": token, "name": "a.txt", "mime": "text/plain", "size": 5})
        ticket = begun["data"]["upload"]
        self.http.call("widget_attach_finish", {"token": token, "upload": ticket, "data": b64(b"hello")})
        ok = self.send(token, "with a file", "c0000011", attachments=[ticket])
        self.assertTrue(ok[1]["ok"])
        again = self.send(token, "with a file again", "c0000012", attachments=[ticket])
        self.assertEqual(again[0], 400)
        self.assertEqual(len(self.ww.drive.files), 1)


class OriginSpoof(Base):
    """The widget lives in an iframe on our own site; the allowed websites are enforced by the browser (frame-ancestors).
    A script that is not a browser can send any Origin or page address, so the server must not rely on them."""

    def test_the_server_does_not_read_an_origin_so_a_spoof_changes_nothing(self):
        text = (Path(__file__).parents[1] / "reckon_sales_agent" / "api_v1_conversations_public.py").read_text(encoding="utf-8")
        self.assertNotIn("Origin", text.replace("origin_allowed", ""))
        self.assertNotIn("Referer", text)

    def test_a_spoofed_page_address_is_stored_stripped_and_does_not_widen_access(self):
        self.http.headers_in["Origin"] = "https://a.example.com"
        status, body, _h = self.http.call("widget_open", {"key": WF.KEY_B, "page_url": "https://a.example.com/x?token=1#f"})
        self.assertEqual(status, 200)       # key B works for anyone holding key B: the key is publishable by design
        stored = [s["page"] for s in self.ww.store.sessions.values()]
        self.assertEqual(stored, ["https://a.example.com/x"])
        self.assertEqual(self.ww.store.sessions[next(iter(self.ww.store.sessions))]["company"], "Company B")

    def test_a_script_without_a_browser_is_still_limited_by_token_and_rate(self):
        for _i in range(abuse.DEFAULT_LIMITS["open"]["ip"] + 5):
            status, body, _h = self.http.call("widget_open", {"key": WF.KEY_A}, ip="bot-ip")
            if status == 429:
                break
        self.assertEqual(status, 429)
        self.assertIn("quickly", body["error"])
        self.assertEqual(self.http.call("widget_open", {"key": WF.KEY_A}, ip="someone-else")[0], 200)

    def test_the_frame_ancestors_header_comes_only_from_the_allowed_list(self):
        self.assertEqual(sessions.frame_ancestors("https://a.example.com"), "https://a.example.com")
        self.assertEqual(sessions.frame_ancestors(""), "'none'")
        self.assertEqual(sessions.frame_ancestors("javascript:alert(1)\nhttp://evil.com *"), "'none'")
        self.assertEqual(sessions.frame_ancestors("https://a.example.com; script-src *"), "https://a.example.com")
        self.assertNotIn(";", sessions.frame_ancestors("https://a.example.com; script-src *"))

    def test_look_alike_origins_do_not_match(self):
        allowed = "https://shop.example.com https://*.partner.example"
        for origin in ("https://shop.example.com.evil.com", "https://evilshop.example.com", "http://shop.example.com",
                       "https://shop.example.com@evil.com", "https://partner.example", "https://x.partner.example.evil.com",
                       "https://shop.example.com:444", "null", "", "https://shop.example.com/\\@evil.com"):
            self.assertFalse(sessions.origin_allowed(origin, allowed), origin)
        self.assertTrue(sessions.origin_allowed("https://deep.sub.partner.example", allowed))


class FloodAndSpam(Base):
    def test_a_flood_from_one_address_is_stopped_with_a_plain_retry_hint(self):
        token = self.start()
        statuses = []
        for i in range(80):
            status, payload, headers = self.send(token, f"message number {i} please", f"c{i:07d}")
            statuses.append(status)
            if status == 429:
                self.assertIn("quickly", payload["error"])
                self.assertGreater(payload["retry_after"], 0)
                self.assertEqual(headers["Retry-After"], str(payload["retry_after"]))
        self.assertIn(429, statuses)
        self.assertLessEqual(len(self.received()), abuse.DEFAULT_LIMITS["send"]["session"])

    def test_the_limit_clears_when_the_window_passes(self):
        token = self.start()
        for i in range(40):
            self.send(token, f"message number {i} please", f"c{i:07d}")
        self.assertEqual(self.send(token, "one more message", "c9999999")[0], 429)
        self.ww.clock.advance(hours=1, seconds=10)
        fresh = self.http.call("widget_poll", {"token": token})
        token = fresh[1]["data"].get("token", token) if fresh[0] == 200 else self.start()
        self.assertEqual(self.send(token, "one more message", "c9999998")[0], 200)

    def test_a_company_wide_flood_cannot_starve_another_company(self):
        limit = abuse.DEFAULT_LIMITS["open"]["company"]
        self.cfg_a["max_new_sessions_per_hour"] = 5
        codes = [self.http.call("widget_open", {"key": WF.KEY_A}, ip=f"ip{i}")[0] for i in range(8)]
        self.assertEqual(codes[:5], [200] * 5)
        self.assertIn(429, codes[5:])
        self.assertEqual(self.http.call("widget_open", {"key": WF.KEY_B}, ip="ip-fresh")[0], 200)
        self.assertGreater(limit, 5)

    def test_spam_is_dropped_silently_and_never_reaches_the_desk(self):
        token = self.start()
        spam = ["CLICK HERE for free money http://x.example http://y.example", "buy followers casino viagra now",
                "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "whatsapp me on 0000 free money click here"]
        for i, text in enumerate(spam):
            status, payload, _h = self.send(token, text, f"s{i:07d}", ip=f"spam{i}")
            self.assertEqual(status, 200)       # the spammer learns nothing
            self.assertIsNone(payload["data"]["id"])
        self.assertEqual(self.received(), [])

    def test_a_filled_honeypot_blocks_the_session_for_good(self):
        token = self.start()
        status, payload, _h = self.send(token, "a perfectly normal message", "c0000001", hp="http://bot.example")
        self.assertIsNone(payload["data"]["id"])
        later = self.send(token, "a perfectly normal message", "c0000002")
        self.assertIsNone(later[1]["data"]["id"])
        self.assertEqual(self.received(), [])

    def test_the_same_text_repeated_is_held_back(self):
        token = self.start()
        self.ww.clock.advance(seconds=5)
        first = self.send(token, "where is my order please", "c0000001")
        self.assertIsNotNone(first[1]["data"]["id"])
        outcomes = []
        for i in range(4):
            self.ww.clock.advance(seconds=5)
            outcomes.append(self.send(token, "where is my order please", f"c000000{i + 2}")[1]["data"]["id"])
        self.assertIn(None, outcomes)

    def test_a_normal_conversation_is_never_blocked_as_spam(self):
        token = self.start()
        lines = ["Hi, I ordered a blue shirt last week.", "The order number is 4471.", "It has not arrived yet.",
                 "Can you check the tracking link for me? https://track.example.com/4471", "আমার অর্ডারটি এখনো আসেনি।",
                 "Thanks a lot!"]
        for i, line in enumerate(lines):
            self.ww.clock.advance(seconds=20)
            payload = self.send(token, line, f"n{i:07d}")[1]
            self.assertIsNotNone(payload["data"]["id"], line)


class MalformedRequests(Base):
    def test_malformed_json_wrong_shape_and_wrong_content_type(self):
        cases = [(b"{not json", "text/plain", 400), (b"[1,2]", "text/plain", 400), (b'"text"', "text/plain", 400),
                 (b"\xff\xfe\x00bad", "text/plain", 400), (b"null", "text/plain", 400),
                 (json.dumps({"key": WF.KEY_A}).encode(), "application/json", 415),
                 (json.dumps({"key": WF.KEY_A}).encode(), "application/x-www-form-urlencoded", 415),
                 (json.dumps({"key": WF.KEY_A}).encode(), "", 415), (b"", "multipart/form-data; boundary=x", 415)]
        for raw, ctype, want in cases:
            status, payload, _h = self.http.call("widget_open", raw=raw, content_type=ctype)
            self.assertEqual(status, want, (raw[:20], ctype))
            self.assertEqual(payload["error"], "The request could not be read.")

    def test_oversize_bodies_are_refused_before_they_are_read(self):
        big = json.dumps({"token": "x", "text": "a" * 30000}).encode()
        status, payload, _h = self.http.call("widget_send", raw=big)
        self.assertEqual(status, 413)
        status, payload, _h = self.http.call("widget_send", raw=b"{}", content_length=10_000_000)
        self.assertEqual(status, 413)
        status, payload, _h = self.http.call("widget_attach_finish", raw=b"x" * (9 * 1024 * 1024))
        self.assertEqual(status, 413)

    def test_a_long_message_is_refused_with_a_sentence_the_visitor_can_act_on(self):
        token = self.start()
        status, payload, _h = self.send(token, "word " * 800)
        self.assertEqual(status, 400)
        self.assertIn("under 2000", payload["error"])
        self.assertEqual(self.received(), [])

    def test_wrong_field_types_never_crash_the_endpoint(self):
        token = self.start()
        for body in ({"token": 5, "text": "hello there", "client_id": "c0000001"},
                     {"token": token, "text": ["a"], "client_id": "c0000001"},
                     {"token": token, "text": "hello there", "client_id": {"x": 1}},
                     {"token": token, "text": "hello there", "client_id": "c0000001", "prechat": "string"},
                     {"token": token, "text": "hello there", "client_id": "c0000001", "prechat": {"name": ["x"], "email": 5}},
                     {"token": token, "text": "hello there", "client_id": "c0000001", "attachments": "abc"},
                     {"token": token, "text": "hello there", "client_id": "c0000001", "attachments": [1, None, {"a": 1}]},
                     {"token": token, "text": "hello there", "client_id": "c0000001", "typing_ms": "fast"},
                     {"token": token, "text": "hello there", "client_id": "c0000001", "locale": 5, "page_url": 5}):
            status, payload, _h = self.http.call("widget_send", body)
            self.assertIn(status, (200, 400, 401), body)
            self.assertNotEqual(status, 500, body)
        self.assertEqual(self.http.errors, [])

    def test_a_server_fault_is_a_generic_sentence_and_is_logged_without_the_body(self):
        token = self.start()
        self.ww.intake_error = RuntimeError("boom with secret body words")
        status, payload, _h = self.send(token, "my private words")
        self.assertEqual(status, 503)
        self.assertEqual(payload["error"], service.TRY_LATER)
        self.assertNotIn("boom", json.dumps(payload))


class HeaderInjection(Base):
    def test_newlines_in_visitor_details_never_reach_a_header_or_a_mail(self):
        token = self.start()
        evil = {"name": "Bob\r\nBcc: attacker@evil.example", "email": "bob@x.example\r\nBcc: attacker@evil.example"}
        status, payload, _h = self.send(token, "hello there", prechat=evil)
        self.assertEqual(status, 400)
        status, payload, _h = self.send(token, "hello there", "c0000002", prechat={"name": "Bob\r\nBcc: a@evil.example"})
        if status == 200:
            for _c, inbound in self.ww.received:
                self.assertNotIn("\r", inbound.sender_name or "")
                self.assertNotIn("\n", inbound.sender_name or "")

    def test_the_transcript_goes_to_one_clean_address_only(self):
        for i, bad in enumerate(("a@x.example\r\nBcc: b@evil.example", "a@x.example,b@evil.example", "a@x.example;b@evil.example",
                    "a@x.example b@evil.example", "a b@x.example", "@x.example", "a@@x.example")):
            ip = f"ip-tr-{i}"
            token = self.start(ip=ip)
            self.ww.clock.advance(seconds=10)
            self.send(token, f"my question number {i} is long enough", f"t{i:07d}", ip=ip)
            status, payload, _h = self.http.call("widget_transcript", {"token": token, "email": bad}, ip=ip)
            self.assertEqual(status, 400, bad)
        self.assertEqual(self.ww.mails, [])
        token = self.start(ip="ip-tr-ok")
        self.ww.clock.advance(seconds=10)
        self.send(token, "my question is long enough", "t9999999", ip="ip-tr-ok")
        status, payload, _h = self.http.call("widget_transcript", {"token": token, "email": "bob@x.example"}, ip="ip-tr-ok")
        self.assertEqual(status, 200)
        to, subject, _body = self.ww.mails[0]
        self.assertEqual(to, "bob@x.example")
        self.assertNotIn("\n", subject)

    @known_finding("F-CA5-03", "The transcript address check accepts angle brackets, commas, semicolons and quotes")
    def test_the_transcript_address_check_is_strict(self):
        """channels/web.py EMAIL is ``^[^@\\s]{1,64}@[^@\\s]{1,190}\\.[^@\\s]{2,24}$``: anything but "@" and white space is
        allowed, so ``<a@x.example>``, ``a,b@x.example`` and ``"a";b@x.example`` pass and reach the mail sender. Fix: allow
        only ``[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]`` before the @ and ``[A-Za-z0-9.-]`` for the domain, and use ``fullmatch``."""
        for i, bad in enumerate(("<a@x.example>", "a,b@x.example", "a;b@x.example", '"a"@x.example', "a@x.example>")):
            ip = f"ip-strict-{i}"
            token = self.start(ip=ip)
            self.ww.clock.advance(seconds=10)
            self.send(token, f"my question number {i} is long enough", f"u{i:07d}", ip=ip)
            status, _payload, _h = self.http.call("widget_transcript", {"token": token, "email": bad}, ip=ip)
            self.assertEqual(status, 400, bad)

    def test_response_headers_never_carry_visitor_input(self):
        token = self.start()
        for body in ({"token": token + "\r\nX-Evil: 1", "text": "hello there", "client_id": "c0000001"},
                     {"key": "k\r\nSet-Cookie: a=b"}):
            for fn in ("widget_send", "widget_open"):
                _s, _p, headers = self.http.call(fn, body)
                self.assertNotIn("X-Evil", headers)
                self.assertNotIn("Set-Cookie", headers)
        _s, _p, headers = self.http.call("widget_open", {"key": WF.KEY_A})
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")

    def test_control_and_bidi_characters_are_removed_from_stored_text(self):
        token = self.start()
        self.send(token, "hel\x00lo\x07 there ‮evil‬ order", "c0000001")
        text = self.received()[0].text
        for ch in ("\x00", "\x07", "‮", "‬"):
            self.assertNotIn(ch, text)

    def test_the_user_agent_is_reduced_to_a_class_and_never_stored_whole(self):
        self.http.headers_in["User-Agent"] = "Mozilla/5.0 (secret-device-id-9981) Mobile\r\nX: y"
        self.start()
        stored = {s["ua"] for s in self.ww.store.sessions.values()}
        self.assertEqual(stored, {"mobile"})


class Enumeration(Base):
    def test_every_wrong_key_gets_the_same_status_body_and_headers(self):
        seen = set()
        for key in ("Z" * 24, "z" * 24, "0" * 24, "short", "", " " * 24, "A" * 23 + "'", "A" * 25, "%00" * 8,
                    WF.KEY_A.lower(), WF.KEY_B[:-1] + "C"):
            status, payload, headers = self.http.call("widget_open", {"key": key})
            seen.add((status, json.dumps(payload, sort_keys=True), tuple(sorted(headers.items()))))
        self.assertEqual(len(seen), 1, seen)

    def test_a_switched_off_chat_is_indistinguishable_from_an_unknown_key(self):
        self.box_a["enabled"] = 0
        off = self.http.call("widget_open", {"key": WF.KEY_A})
        unknown = self.http.call("widget_open", {"key": "Q" * 24})
        self.assertEqual(off, unknown)

    def test_a_valid_token_on_a_chat_that_was_switched_off_is_refused_plainly(self):
        token = self.start()
        self.cfg_a["allowed_origins"] = ""
        status, payload, _h = self.send(token)
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"], service.NOT_AVAILABLE)


class Attachments(Base):
    def begin(self, token, name, mime, size):
        return self.http.call("widget_attach_begin", {"token": token, "name": name, "mime": mime, "size": size})

    def finish(self, token, ticket, data):
        return self.http.call("widget_attach_finish", {"token": token, "upload": ticket, "data": b64(data)})

    def upload(self, name, mime, data, claimed_size=None):
        self._n = getattr(self, "_n", 0) + 1
        ip = f"ip-up-{self._n}"
        token = self.start(ip=ip)
        status, begun, _h = self.http.call("widget_attach_begin", {"token": token, "name": name, "mime": mime,
                                                                    "size": len(data) if claimed_size is None else claimed_size}, ip=ip)
        if status != 200:
            return status, begun
        status, done, _h = self.http.call("widget_attach_finish", {"token": token, "upload": begun["data"]["upload"],
                                                                    "data": b64(data)}, ip=ip)
        return status, done

    PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
    JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
    PDF = b"%PDF-1.4\n" + b"x" * 40

    def test_good_files_are_stored_in_drive_only(self):
        for name, mime, data in (("a.png", "image/png", self.PNG), ("a.jpg", "image/jpeg", self.JPG),
                                 ("a.pdf", "application/pdf", self.PDF), ("a.txt", "text/plain", b"plain words")):
            status, done = self.upload(name, mime, data)
            self.assertEqual(status, 200, (name, done))
        self.assertEqual(len(self.ww.drive.files), 4)
        self.assertEqual(self.ww.drive.file_rows_created, 0)

    def test_wrong_magic_bytes_are_refused(self):
        for name, mime, data in (("a.png", "image/png", b"MZ\x90\x00" + b"\x00" * 40), ("a.jpg", "image/jpeg", self.PNG),
                                 ("a.pdf", "application/pdf", b"<html><script>alert(1)</script></html>"),
                                 ("a.png", "image/png", b"GIF89a" + b"\x00" * 20), ("a.webp", "image/webp", b"RIFF" + b"\x00" * 30),
                                 ("a.txt", "text/plain", self.PNG), ("a.txt", "text/plain", b"<script>alert(1)</script>"),
                                 ("a.txt", "text/plain", b"binary\x00data")):
            status, done = self.upload(name, mime, data)
            self.assertEqual(status, 400, (name, data[:12]))
        self.assertEqual(self.ww.drive.files, {})

    def test_double_extensions_and_dangerous_names_are_refused_before_any_bytes(self):
        for i, name in enumerate(("a.php.jpg", "a.jpg.php", "a.exe.png", "a.html", "a.svg", "a.sh", "a.js.txt", "a.png.exe", "a.PHP.PNG",
                     "a", ".png", "a.gif", "a.zip", "a.docx", "a.pdf.html", "a.jsp.png", "a.xml")):
            token = self.start(ip=f"ip-name-{i}")
            status, payload, _h = self.http.call("widget_attach_begin", {"token": token, "name": name, "mime": "image/png",
                                                                          "size": 100}, ip=f"ip-name-{i}")
            self.assertEqual(status, 400, name)

    def test_path_tricks_in_names_become_plain_names(self):
        token = self.start()
        for name in ("../../etc/passwd.png", "..\\..\\windows\\x.png", "/etc/shadow.txt", "a\x00.png"):
            status, begun, _h = self.begin(token, name, "image/png" if name.endswith("png") else "text/plain", 5)
            if status == 200:
                status, done, _h = self.finish(token, begun["data"]["upload"],
                                               self.PNG if name.endswith("png") else b"hello")
                if status == 200:
                    self.assertNotIn("/", done["data"]["name"])
                    self.assertNotIn("\\", done["data"]["name"])
                    self.assertNotIn("\x00", done["data"]["name"])
                    self.assertNotIn("..", done["data"]["name"])

    def test_oversize_is_refused_by_announcement_and_by_content(self):
        token = self.start()
        status, _p, _h = self.begin(token, "a.png", "image/png", 6 * 1024 * 1024)
        self.assertEqual(status, 400)
        status, _p, _h = self.begin(token, "a.png", "image/png", -5)
        self.assertEqual(status, 400)
        status, _p, _h = self.begin(token, "a.png", "image/png", "many")
        self.assertEqual(status, 400)
        status, done = self.upload("a.png", "image/png", self.PNG + b"\x00" * 50_000, claimed_size=10)
        self.assertEqual(status, 400)           # sent more than announced
        self.assertEqual(self.ww.drive.files, {})
        self.assertRaises(Exception, uploads.decode_data, "A" * (8 * 1024 * 1024))  # noqa: B017

    def test_bad_base64_empty_and_mismatched_types_are_refused(self):
        token = self.start()
        _s, begun, _h = self.begin(token, "a.png", "image/png", 10)
        status, _p, _h = self.http.call("widget_attach_finish", {"token": token, "upload": begun["data"]["upload"], "data": "!!!notbase64"})
        self.assertEqual(status, 400)
        status, _p, _h = self.begin(token, "a.png", "application/pdf", 10)      # name says png, client claims pdf
        self.assertEqual(status, 200)                                           # the server uses the extension's type
        status, done = self.upload("a.png", "image/png", b"")
        self.assertIn(status, (400,))

    def test_a_second_finish_on_the_same_ticket_is_refused(self):
        token = self.start()
        _s, begun, _h = self.begin(token, "a.txt", "text/plain", 5)
        ticket = begun["data"]["upload"]
        self.assertEqual(self.finish(token, ticket, b"hello")[0], 200)
        self.assertEqual(self.finish(token, ticket, b"other")[0], 400)
        self.assertEqual(len(self.ww.drive.files), 1)

    def test_files_are_off_unless_the_company_turned_them_on(self):
        self.cfg_a["allow_visitor_attachments"] = 0
        token = self.start()
        self.assertEqual(self.begin(token, "a.png", "image/png", 10)[0], 400)

    def test_attachment_flood_is_limited(self):
        token = self.start()
        codes = [self.begin(token, "a.txt", "text/plain", 5)[0] for _ in range(20)]
        self.assertIn(429, codes)
        self.assertEqual(self.ww.drive.file_rows_created, 0)

    def test_drive_down_gives_a_plain_sentence_and_loses_nothing_else(self):
        token = self.start()
        _s, begun, _h = self.begin(token, "a.txt", "text/plain", 5)
        self.ww.drive.unavailable = True
        status, payload, _h = self.finish(token, begun["data"]["upload"], b"hello")
        self.assertEqual(status, 400)
        self.assertIn("Drive", payload["error"])
        self.ww.drive.unavailable = False
        self.assertEqual(self.send(token, "still works fine")[0], 200)
        self.assertEqual(len(self.received()), 1)


class NothingLeaks(Base):
    def test_no_answer_holds_a_stack_trace_a_path_or_a_company(self):
        token = self.start()
        replies = [self.http.call("widget_open", raw=b"{"), self.send("bad"), self.send(token, ""), self.send(token, "x" * 5000),
                   self.http.call("widget_poll", {"token": "bad"}), self.http.call("csat_submit", {"token": "bad", "rating": 5})]
        for _status, payload, headers in replies:
            blob = json.dumps(payload) + json.dumps(headers)
            for banned in ("Traceback", "File \"", ".py", "Company A", "Company B", "INBOX-", "frappe", "Exception", "sqlite", "SELECT"):
                self.assertNotIn(banned, blob)


if __name__ == "__main__":
    unittest.main()
