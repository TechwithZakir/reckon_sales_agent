import base64
import unittest
from datetime import date

from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.contracts.providers import ProviderCapability
from reckon_sales_agent.media.video.service import (
    GOOGLE_VIDEO_KEY,
    VideoSettings,
    VideoStudioService,
)
from reckon_sales_agent.providers.video_factory import build_video_provider
from reckon_sales_agent.providers.video_google import (
    CONFIG_KEY,
    GoogleVideoProvider,
    readiness,
)
from reckon_sales_agent.providers.video_registry import (
    SEED_VIDEO_MODELS,
    VideoRouteRequest,
    merge_video_registry,
    route_video,
)

KEY = "AIza-secret-key-123"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class Resp:
    def __init__(self, status=200, body=None, content=b""):
        self.status_code, self._body, self.content = status, body, content

    def json(self):
        if self._body is None:
            raise ValueError("x")
        return self._body


class Http:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def inline(data=b"MP4DATA"):
    return Resp(body={"steps": [{"type": "model_output", "content": [
        {"type": "video", "mime_type": "video/mp4", "data": base64.b64encode(data).decode()}]}]})


def uri(file_id="abc123"):
    return Resp(body={"steps": [{"content": [{"type": "video", "uri":
        f"https://generativelanguage.googleapis.com/v1beta/files/{file_id}:download?alt=media"}]}]})


def provider(http, **kw):
    return GoogleVideoProvider(KEY, http=http, sleep=lambda s: None, **kw)


class AdapterTests(unittest.TestCase):
    def test_request_shape_and_key_in_header_only(self):
        http = Http(inline())
        clip, meta = provider(http).generate_scene("A shop at dawn", 7.2, "9:16", [PNG])
        self.assertEqual(clip, b"MP4DATA")
        method, url, kw = http.calls[0]
        self.assertEqual((method, url), ("POST", "https://generativelanguage.googleapis.com/v1beta/interactions"))
        self.assertEqual(kw["headers"], {"x-goog-api-key": KEY})
        self.assertNotIn(KEY, url)
        body = kw["json"]
        self.assertEqual(body["model"], "gemini-omni-1.2-flash")
        self.assertEqual(body["response_format"], {"type": "video", "aspect_ratio": "9:16", "duration": "8s",
                                                   "resolution": "720p", "delivery": "uri"})
        self.assertEqual(body["input"][1]["mime_type"], "image/png")
        self.assertEqual(meta["seconds"], 8)

    def test_duration_is_clamped_to_3_to_15(self):
        self.assertEqual(provider(Http()).estimate_cost(1, "9:16", "standard"), round(0.07 * 3, 6))
        self.assertEqual(provider(Http()).estimate_cost(99, "9:16", "premium"), round(0.104 * 15, 6))

    def test_square_and_bad_inputs_refused_without_a_call(self):
        http = Http()
        with self.assertRaises(ValidationFailed):
            provider(http).generate_scene("x", 5, "1:1", [])
        with self.assertRaises(ValidationFailed):
            provider(http).generate_scene("  ", 5, "9:16", [])
        with self.assertRaises(ValidationFailed):
            provider(http).generate_scene("x", 5, "9:16", [b"not an image"])
        self.assertEqual(http.calls, [])

    def test_missing_key_says_video_is_ready_when_a_key_is_added(self):
        with self.assertRaises(ProviderRejected) as ctx:
            GoogleVideoProvider("", http=Http()).generate_scene("x", 5, "9:16", [])
        self.assertEqual(ctx.exception.code, "provider_not_configured")
        self.assertIn("Video is ready when a Google key is added", ctx.exception.message_for_user)

    def test_uri_delivery_polls_then_downloads_with_the_header(self):
        http = Http(uri(), Resp(body={"state": "PROCESSING"}), Resp(body={"state": "ACTIVE"}), Resp(content=b"BIGCLIP"))
        clip, _ = provider(http).generate_scene("x", 5, "16:9", [])
        self.assertEqual(clip, b"BIGCLIP")
        self.assertEqual(http.calls[3][1], "https://generativelanguage.googleapis.com/v1beta/files/abc123:download?alt=media")
        self.assertEqual(http.calls[3][2]["headers"], {"x-goog-api-key": KEY})

    def test_foreign_uri_is_never_followed(self):
        bad = Resp(body={"steps": [{"content": [{"type": "video", "uri": "https://evil.example/files/abc:download"}]}]})
        http = Http(bad)
        with self.assertRaises(ProviderUnavailable):
            provider(http).generate_scene("x", 5, "9:16", [])
        self.assertEqual(len(http.calls), 1)

    def test_failed_file_and_poll_timeout(self):
        with self.assertRaises(ProviderRejected):
            provider(Http(uri(), Resp(body={"state": "FAILED"}))).generate_scene("x", 5, "9:16", [])
        ticks = iter(range(0, 10000, 400))
        slow = GoogleVideoProvider(KEY, http=Http(uri(), *[Resp(body={"state": "PROCESSING"})] * 5),
                                   sleep=lambda s: None, now=lambda: next(ticks))
        with self.assertRaises(Timeout):
            slow.generate_scene("x", 5, "9:16", [])

    def test_errors_are_typed_and_never_carry_key_or_prompt(self):
        for status, kind in ((401, ProviderRejected), (429, ProviderUnavailable), (500, ProviderUnavailable),
                             (400, ProviderRejected)):
            with self.assertRaises(kind) as ctx:
                provider(Http(Resp(status=status))).generate_scene("secret prompt", 5, "9:16", [])
            text = f"{ctx.exception.message_for_user}|{ctx.exception!r}|{ctx.exception}"
            self.assertNotIn(KEY, text)
            self.assertNotIn("secret prompt", text)
            self.assertNotIn("image service", ctx.exception.message_for_user)
        with self.assertRaises(ProviderUnavailable) as ctx:
            provider(Http(ConnectionError(f"boom {KEY}"))).generate_scene("x", 5, "9:16", [])
        self.assertNotIn(KEY, str(ctx.exception) + ctx.exception.message_for_user + repr(provider(Http())))

    def test_empty_or_missing_output(self):
        with self.assertRaises(ProviderRejected):
            provider(Http(Resp(body={"steps": []}))).generate_scene("x", 5, "9:16", [])
        with self.assertRaises(ProviderUnavailable):
            provider(Http(inline(b""))).generate_scene("x", 5, "9:16", [])
        with self.assertRaises(ProviderUnavailable):
            provider(Http(Resp(body=None))).generate_scene("x", 5, "9:16", [])


class WiringTests(unittest.TestCase):
    def test_readiness_wording(self):
        self.assertEqual(readiness(lambda k: ""), {"ready": False,
                                                   "message": "Video is ready when a Google key is added."})
        self.assertTrue(readiness(lambda k: KEY if k == CONFIG_KEY else "")["ready"])

    def test_seeded_and_built_by_the_factory(self):
        entry = next(e for e in SEED_VIDEO_MODELS if e.key == GOOGLE_VIDEO_KEY)
        self.assertEqual(entry.capability, ProviderCapability.VIDEO)
        self.assertEqual(entry.unit_price(date(2026, 12, 16)), 0.07)
        built = build_video_provider(entry, lambda k: KEY if k == CONFIG_KEY else "")
        self.assertIsInstance(built, GoogleVideoProvider)

    def test_router_picks_google_unless_excluded_and_service_excludes_it_without_a_key(self):
        reg = merge_video_registry([])
        req = VideoRouteRequest("acme", ProviderCapability.VIDEO)
        self.assertEqual(route_video(reg, req).primary.key, GOOGLE_VIDEO_KEY)

        class Media:
            def registry_rows(self):
                return []

        for ready, ok in ((False, False), (True, True)):
            service = VideoStudioService.__new__(VideoStudioService)
            service.settings, service.media = VideoSettings(google_video_ready=ready), Media()
            try:
                chosen = service._route("acme", ProviderCapability.VIDEO, "standard", "English", {}).primary.key
            except ValidationFailed as exc:
                self.assertIn("Video is ready when a Google key is added", exc.message_for_user)
                chosen = None
            self.assertEqual(chosen == GOOGLE_VIDEO_KEY, ok)


if __name__ == "__main__":
    unittest.main()
