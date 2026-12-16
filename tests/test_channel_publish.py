"""Channel adapters: publish, status, expired tokens and limits against a faked HTTP layer (no network, no secrets)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.providers.social import ChannelError, adapter_for  # noqa: E402
from reckon_sales_agent.providers.social.fakes import FakeTransport  # noqa: E402
from reckon_sales_agent.providers.social.http import Reply  # noqa: E402

TOKEN = "tok-SECRET-123456"
APP = Path(__file__).parents[1] / "reckon_sales_agent"


def make(platform, *replies, account="1000", allow=True):
    transport = FakeTransport(*replies)
    return adapter_for(platform, account, TOKEN, transport=transport, allow_publish=allow), transport


class LinkedInPublishTests(unittest.TestCase):
    def test_image_post_uploads_then_posts_and_reads_the_urn_header(self):
        li, t = make("LinkedIn",
                     Reply(200, {"value": {"uploadUrl": "https://www.linkedin.com/dms-uploads/abc?x=1", "image": "urn:li:image:9"}}),
                     Reply(201, {}), Reply(201, {}, {"x-restli-id": "urn:li:share:77"}))
        result = li.publish("Hello", image_bytes=b"PNG", alt_text="A van")
        self.assertEqual((result.id, result.url), ("urn:li:share:77", "https://www.linkedin.com/feed/update/urn:li:share:77"))
        self.assertEqual([c[0] for c in t.calls], ["POST", "PUT", "POST"])
        body = t.calls[2][2]["json"]
        self.assertEqual(body["author"], "urn:li:organization:1000")
        self.assertEqual(body["content"]["media"], {"id": "urn:li:image:9", "altText": "A van"})

    def test_an_upload_address_outside_linkedin_is_never_used(self):
        li, t = make("LinkedIn", Reply(200, {"value": {"uploadUrl": "https://evil.example/up", "image": "urn:li:image:9"}}))
        with self.assertRaises(ChannelError):
            li.publish("Hello", image_bytes=b"PNG")
        self.assertEqual(len(t.calls), 1)                     # the bytes were not sent anywhere

    def test_status(self):
        li, _ = make("LinkedIn", Reply(200, {"id": "urn:li:share:77", "lifecycleState": "PUBLISHED"}))
        self.assertEqual(li.post_status("urn:li:share:77").state, "published")


class XPublishTests(unittest.TestCase):
    def test_is_a_stub_until_the_owner_switches_it_on(self):
        x, t = make("X", allow=False)
        with self.assertRaises(ChannelError) as ctx:
            x.publish("hi")
        self.assertTrue(ctx.exception.manual)
        self.assertEqual(t.calls, [])

    def test_post_and_status(self):
        x, t = make("X", Reply(201, {"data": {"id": "1346889436626259968", "text": "hi"}}),
                    Reply(200, {"data": {"id": "1346889436626259968", "text": "hi"}}))
        r = x.publish("hi")
        self.assertEqual((r.id, t.calls[0][1]), ("1346889436626259968", "https://api.x.com/2/tweets"))
        self.assertEqual(x.post_status(r.id).state, "published")

    def test_credits_depleted_is_paid_and_manual(self):
        x, _ = make("X", Reply(402, {"title": "CreditsDepleted", "detail": "no credits", "type": "about:blank"}))
        with self.assertRaises(ChannelError) as ctx:
            x.publish("hi")
        self.assertEqual((ctx.exception.kind, ctx.exception.manual), ("paid", True))

    def test_pictures_stay_manual(self):
        x, _ = make("X")
        with self.assertRaises(ChannelError):
            x.publish("hi", image_bytes=b"x")


class TikTokPublishTests(unittest.TestCase):
    INIT = {"data": {"publish_id": "v_pub_url~v2.123", "upload_url": "https://open-upload.tiktokapis.com/video/?upload_id=1&upload_token=t"},
            "error": {"code": "ok", "message": "", "log_id": "x"}}

    def test_private_by_default_then_status(self):
        tt, t = make("TikTok", Reply(200, self.INIT), Reply(201, {}),
                     Reply(200, {"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [7654]},
                                 "error": {"code": "ok"}}))
        r = tt.publish("caption", video_bytes=b"0123456789")
        self.assertEqual(r.id, "v_pub_url~v2.123")
        self.assertEqual(t.calls[0][2]["json"]["post_info"]["privacy_level"], "SELF_ONLY")
        self.assertEqual(t.calls[1][2]["headers"]["Content-Range"], "bytes 0-9/10")
        status = tt.post_status(r.id)
        self.assertEqual((status.state, status.post_id), ("published", "7654"))

    def test_stub_when_off_and_hostile_upload_url_refused(self):
        tt, _ = make("TikTok", allow=False)
        with self.assertRaises(ChannelError):
            tt.publish("c", video_bytes=b"x")
        bad = dict(self.INIT, data={"publish_id": "p", "upload_url": "http://169.254.169.254/x"})
        tt2, t2 = make("TikTok", Reply(200, bad))
        with self.assertRaises(ChannelError):
            tt2.publish("c", video_bytes=b"x")
        self.assertEqual(len(t2.calls), 1)

    def test_failed_status_and_unaudited_app(self):
        tt, _ = make("TikTok", Reply(200, {"data": {"status": "FAILED", "fail_reason": "file_format_check_failed"},
                                           "error": {"code": "ok"}}))
        self.assertEqual(tt.post_status("p").state, "failed")
        tt2, _ = make("TikTok", Reply(403, {"error": {"code": "unaudited_client_can_only_post_to_private_accounts"}}))
        with self.assertRaises(ChannelError) as ctx:
            tt2.publish("c", video_bytes=b"x")
        self.assertEqual(ctx.exception.kind, "review")


class YouTubePublishTests(unittest.TestCase):
    def test_resumable_upload_and_status(self):
        yt, t = make("YouTube Shorts",
                     Reply(200, {}, {"location": "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=U"}),
                     Reply(200, {"kind": "youtube#video", "id": "abc123"}),
                     Reply(200, {"items": [{"id": "abc123", "status": {"uploadStatus": "processed"}}]}))
        r = yt.publish("Line one\nmore", video_bytes=b"mp4")
        self.assertEqual((r.id, r.url), ("abc123", "https://www.youtube.com/shorts/abc123"))
        meta = t.calls[0][2]["json"]
        self.assertTrue(meta["snippet"]["title"].endswith("#Shorts"))
        self.assertEqual(meta["status"]["privacyStatus"], "private")
        self.assertEqual(yt.post_status("abc123").state, "published")

    def test_stub_off_and_foreign_upload_address(self):
        yt, _ = make("YouTube Shorts", allow=False)
        with self.assertRaises(ChannelError):
            yt.publish("t", video_bytes=b"x")
        yt2, t2 = make("YouTube Shorts", Reply(200, {}, {"location": "https://evil.example/u"}))
        with self.assertRaises(ChannelError):
            yt2.publish("t", video_bytes=b"x")
        self.assertEqual(len(t2.calls), 1)

    def test_upload_quota(self):
        body = {"error": {"code": 403, "errors": [{"reason": "uploadLimitExceeded"}], "message": "x"}}
        yt, _ = make("YouTube Shorts", Reply(403, body))
        with self.assertRaises(ChannelError) as ctx:
            yt.publish("t", video_bytes=b"x")
        self.assertEqual(ctx.exception.kind, "quota")


class SeveralPagesTests(unittest.TestCase):
    def test_each_adapter_posts_only_to_its_own_page_with_its_own_token(self):
        for page, token in (("111", "tok-A-aaaaaa"), ("222", "tok-B-bbbbbb")):
            transport = FakeTransport(Reply(200, {"id": f"{page}_9"}))
            fb = adapter_for("Facebook Page", page, token, transport=transport)
            result = fb.publish("Hi", link="https://reckon.tech")
            method, url, kw = transport.calls[0]
            self.assertEqual(url, f"https://graph.facebook.com/v23.0/{page}/feed")
            self.assertEqual(kw["data"]["access_token"], token)
            self.assertEqual(result.url, f"https://www.facebook.com/{page}_9")

    def test_picture_is_uploaded_as_bytes(self):
        transport = FakeTransport(Reply(200, {"id": "5", "post_id": "111_5"}))
        r = adapter_for("Facebook Page", "111", TOKEN, transport=transport).publish("Hi", image_bytes=b"PNG")
        self.assertEqual(r.id, "111_5")
        self.assertIn("source", transport.calls[0][2]["files"])
        self.assertNotIn("url", transport.calls[0][2]["data"])

    def test_no_page_means_no_post(self):
        fb = adapter_for("Facebook Page", "", TOKEN, transport=FakeTransport())
        with self.assertRaises(ChannelError):
            fb.publish("Hi")

    def test_the_variant_account_is_required_and_company_checked(self):
        src = (APP / "agents" / "social_agent.py").read_text(encoding="utf-8")
        body = src.split("def account_for_variant")[1].split("def publish_with_adapter")[0]
        for needle in ("not account", "doc.company != company", "not doc.enabled", "doc.platform != platform"):
            self.assertIn(needle, body)
        self.assertNotIn("get_all", body)                     # never "the first enabled account"


class NoSecretsTests(unittest.TestCase):
    CASES = {
        "Facebook Page": (401, {"error": {"message": f"Invalid OAuth access token {TOKEN} https://graph.facebook.com/?access_token={TOKEN}", "code": 190}}),
        "Instagram": (401, {"error": {"message": f"x {TOKEN}", "code": 190}}),
        "LinkedIn": (401, {"status": 401, "serviceErrorCode": 65601, "code": "REVOKED_ACCESS_TOKEN", "message": f"The token used in the request has been revoked {TOKEN}"}),
        "X": (401, {"title": "Unauthorized", "detail": f"Unauthorized {TOKEN}", "status": 401}),
        "TikTok": (401, {"error": {"code": "access_token_invalid", "message": f"bad {TOKEN}"}}),
        "YouTube Shorts": (401, {"error": {"code": 401, "message": f"Invalid Credentials {TOKEN}", "errors": [{"reason": "authError"}], "status": "UNAUTHENTICATED"}}),
    }

    def test_expired_token_asks_to_reconnect_and_leaks_nothing(self):
        for platform, (status, body) in self.CASES.items():
            ad, _ = make(platform, Reply(status, body))
            with self.assertRaises(ChannelError) as ctx:
                ad.check_account()
            e = ctx.exception
            self.assertTrue(e.reconnect, platform)
            self.assertNotIn(TOKEN, str(e) + repr(e) + e.vendor_code, platform)
            self.assertNotIn("http", str(e).lower(), platform)

    def test_rate_limits_carry_the_wait_and_leak_nothing(self):
        for platform, body in (("LinkedIn", {"status": 429, "message": TOKEN}), ("X", {"title": "Too Many Requests", "detail": TOKEN}),
                               ("TikTok", {"error": {"code": "rate_limit_exceeded", "message": TOKEN}}),
                               ("YouTube Shorts", {"error": {"code": 429, "message": TOKEN}}),
                               ("Facebook Page", {"error": {"code": 4, "message": TOKEN}})):
            ad, _ = make(platform, Reply(429, body, {"retry-after": "45"}))
            with self.assertRaises(ChannelError) as ctx:
                ad.check_account()
            self.assertEqual((ctx.exception.kind, ctx.exception.retry_after), ("rate", 45), platform)
            self.assertNotIn(TOKEN, str(ctx.exception))

    def test_token_set_repr_hides_tokens(self):
        from reckon_sales_agent.providers.social.types import TokenSet

        self.assertNotIn("abc", repr(TokenSet("abc", "def", 1)))

    def test_no_adapter_source_logs_or_returns_the_token(self):
        import re

        for path in (APP / "providers" / "social").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"(print|logger?\.\w+|log_error)\(.*token", text), path.name)


if __name__ == "__main__":
    unittest.main()
