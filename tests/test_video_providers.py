import unittest
from types import SimpleNamespace

from reckon_sales_agent.contracts.errors import (
    BudgetExceeded,
    ProviderRejected,
    ProviderUnavailable,
    ValidationFailed,
)
from reckon_sales_agent.contracts.providers import ModelSpec, PriceTier, ProviderCapability
from reckon_sales_agent.providers.media.routing import next_fallback
from reckon_sales_agent.providers.stt_fake import FakeSTTProvider
from reckon_sales_agent.providers.stt_openai import OpenAISTTProvider
from reckon_sales_agent.providers.tts_fake import FakeTTSProvider, parse_wav
from reckon_sales_agent.providers.tts_openai import OpenAITTSProvider
from reckon_sales_agent.providers.video_factory import build_video_provider
from reckon_sales_agent.providers.video_fake import FakeVideoProvider, parse_fake_clip
from reckon_sales_agent.providers.video_registry import (
    SEED_VIDEO_MODELS,
    VideoModelEntry,
    VideoRouteRequest,
    merge_video_registry,
    route_video,
)
from reckon_sales_agent.providers.video_unconfigured import UnconfiguredVideoProvider

V, T, S = ProviderCapability.VIDEO, ProviderCapability.TTS, ProviderCapability.STT


def req(cap, **kw):
    kw.setdefault("exclude", frozenset({"google/gemini-omni-1.2-flash"}))     # Google video needs its key
    return VideoRouteRequest(company="acme", capability=cap, allow_fake=True, **kw)


class FakeProviderTests(unittest.TestCase):
    def test_fake_video_is_deterministic_placeholder(self):
        p = FakeVideoProvider(price_per_second=0.1)
        a, meta = p.generate_scene("a shop", 4, "9:16", [])
        b, _ = p.generate_scene("a shop", 4, "9:16", [])
        self.assertEqual(a, b)
        self.assertEqual(parse_fake_clip(a)["seconds"], 4)
        self.assertEqual(p.estimate_cost(4, "9:16", "standard"), 0.4)
        self.assertEqual(meta["provider"], "fake")

    def test_fake_tts_stt_round_trip_with_valid_wav(self):
        audio, meta = FakeTTSProvider().synthesize("Buy now. Save today.", "English")
        duration, text = parse_wav(audio)
        self.assertAlmostEqual(duration, meta["seconds"], places=1)
        segments = FakeSTTProvider().transcribe(audio, "English")
        self.assertEqual([s[2] for s in segments], ["Buy now.", "Save today."])
        self.assertLessEqual(segments[-1][1], duration + 0.01)

    def test_failure_injection_and_language(self):
        p = FakeTTSProvider(fail_with=[ProviderUnavailable("busy")], languages=("English",))
        with self.assertRaises(ProviderUnavailable):
            p.synthesize("hello", "English")
        self.assertTrue(p.synthesize("hello", "English")[0])
        with self.assertRaises(ValidationFailed):
            p.synthesize("hello", "Bangla")

    def test_unconfigured_video_stub_says_so_plainly(self):
        with self.assertRaises(ProviderRejected) as ctx:
            UnconfiguredVideoProvider().generate_scene("x", 3, "9:16", [])
        self.assertIn("Video is ready when a Google key is added", ctx.exception.message_for_user)


class RoutingTests(unittest.TestCase):
    def test_fake_only_with_allow_fake(self):
        reg = merge_video_registry([])
        with self.assertRaises(ValidationFailed) as ctx:
            route_video(reg, VideoRouteRequest("acme", V, exclude=frozenset({"google/gemini-omni-1.2-flash"})))
        self.assertIn("Video is ready when a Google key is added", ctx.exception.message_for_user)
        self.assertEqual(route_video(reg, req(V)).primary.spec.provider, "fake")

    def test_real_voice_preferred_over_fake_even_when_fake_allowed(self):
        self.assertEqual(route_video(merge_video_registry([]), req(T)).primary.spec.provider, "openai")

    def test_company_allowlist_restricts_to_fake_when_listed(self):
        r = route_video(merge_video_registry([]), req(T, allowed_providers=frozenset({"fake"})))
        self.assertEqual(r.primary.spec.provider, "fake")

    def test_bangla_voice_routes_to_google_and_fails_plainly_without_it(self):
        decision = route_video(merge_video_registry([]), VideoRouteRequest("acme", T, language="Bangla"))
        self.assertEqual(decision.primary.key, "google/google-tts-wavenet")        # bn-IN voices (no bn-BD exists)
        economy = route_video(merge_video_registry([]), VideoRouteRequest("acme", T, tier="economy", language="Bangla"))
        self.assertEqual(economy.primary.key, "google/google-tts-standard")
        with self.assertRaises(ValidationFailed) as ctx:
            route_video(merge_video_registry([]), VideoRouteRequest(
                "acme", T, language="Bangla", allowed_providers=frozenset({"openai"})))
        self.assertIn("not available in Bangla", ctx.exception.message_for_user)

    def test_bangla_transcription_is_offered(self):
        self.assertEqual(route_video(merge_video_registry([]), VideoRouteRequest("acme", S, language="Bangla")).primary.key,
                         "openai/gpt-transcribe")

    def test_tier_order_and_budget(self):
        reg = merge_video_registry([])
        self.assertEqual(route_video(reg, req(T, tier="premium")).primary.spec.model, "tts-1-hd")
        self.assertEqual(route_video(reg, req(T, tier="standard")).primary.spec.model, "gpt-4o-mini-tts")
        cheap = route_video(reg, req(T, tier="premium", max_unit_price=0.00002)).primary
        self.assertEqual(cheap.spec.model, "gpt-4o-mini-tts")
        with self.assertRaises(BudgetExceeded):
            route_video(reg, VideoRouteRequest("acme", T, max_unit_price=0.000001))

    def test_tenant_allowlist_on_model(self):
        row = {"capability": "video", "provider": "acme-labs", "model": "v1", "unit_price": 0.2, "tier": "standard",
               "tenant_allowlist": "beta", "languages": "English"}
        reg = merge_video_registry([row])
        self.assertEqual(route_video(reg, req(V)).primary.spec.provider, "fake")
        row["tenant_allowlist"] = "acme"
        self.assertEqual(route_video(merge_video_registry([row]), req(V, tier="standard")).primary.spec.provider, "acme-labs")

    def test_fallback_is_logged_and_same_retention(self):
        reg = merge_video_registry([])
        decision = route_video(reg, req(T, tier="standard"))
        step = next_fallback(decision, [decision.primary.key], "provider_unavailable")
        self.assertEqual((step[0].key, step[1].cross_retention), ("openai/tts-1-hd", False))
        fake = next_fallback(route_video(reg, req(T, tier="premium")), ["openai/tts-1-hd", "openai/gpt-4o-mini-tts"], "x")
        self.assertIsNone(fake)           # the fake voice has another retention policy: never a silent cross-vendor step
        self.assertTrue(all(e.spec.retention_policy == decision.primary.spec.retention_policy for e in decision.fallbacks))

    def test_bad_rows_skipped(self):
        reg = merge_video_registry([{"capability": "video", "provider": "x"}, {"capability": "image"}])
        self.assertEqual(len(reg), len(SEED_VIDEO_MODELS))

    def test_seed_prices_use_unit_per_capability(self):
        units = {e.capability: e.unit for e in SEED_VIDEO_MODELS}
        self.assertEqual(units, {V: "second", T: "character", S: "minute"})

    def test_factory(self):
        by_key = {e.key: e for e in SEED_VIDEO_MODELS}
        self.assertIsInstance(build_video_provider(by_key["fake/fake-video-1"], lambda k: ""), FakeVideoProvider)
        self.assertIsInstance(build_video_provider(by_key["openai/gpt-transcribe"], lambda k: "sk-x"), OpenAISTTProvider)
        spec = ModelSpec(provider="vendorx", model="m", display_name="m", capabilities=[V],
                         pricing=[PriceTier(effective_from="2026-01-01", unit="second", price=0.1)])
        self.assertIsInstance(build_video_provider(VideoModelEntry(spec=spec), lambda k: ""), UnconfiguredVideoProvider)


class StubSpeech:
    def __init__(self, data=b"ID3audio", boom=None):
        self.data, self.boom, self.kwargs = data, boom, None

    def create(self, **kw):
        self.kwargs = kw
        if self.boom:
            raise self.boom
        return SimpleNamespace(content=self.data)


class OpenAIAdapterTests(unittest.TestCase):
    def test_tts_shape_and_args(self):
        speech = StubSpeech()
        client = SimpleNamespace(audio=SimpleNamespace(speech=speech))
        data, meta = OpenAITTSProvider("sk-secret", client=client).synthesize("Hello there", "English")
        self.assertEqual((data, meta["format"]), (b"ID3audio", "mp3"))
        self.assertEqual(speech.kwargs["input"], "Hello there")
        self.assertEqual(speech.kwargs["response_format"], "mp3")
        self.assertNotIn("sk-secret", repr(OpenAITTSProvider("sk-secret")))

    def test_tts_bangla_unsupported_plain_message_no_call(self):
        speech = StubSpeech()
        with self.assertRaises(ValidationFailed) as ctx:
            OpenAITTSProvider("k", client=SimpleNamespace(audio=SimpleNamespace(speech=speech))).synthesize("আমরা", "Bangla")
        self.assertIn("not available in Bangla", ctx.exception.message_for_user)
        self.assertIsNone(speech.kwargs)

    def test_tts_errors_typed_without_sdk_text(self):
        class RateLimitError(Exception):
            status_code = 429
        client = SimpleNamespace(audio=SimpleNamespace(speech=StubSpeech(boom=RateLimitError("key sk-secret leaked"))))
        with self.assertRaises(ProviderUnavailable) as ctx:
            OpenAITTSProvider("sk-secret", client=client).synthesize("hi", "English")
        self.assertNotIn("sk-secret", ctx.exception.detail + ctx.exception.message_for_user)

    def test_tts_missing_key(self):
        with self.assertRaises(ProviderRejected) as ctx:
            OpenAITTSProvider("").synthesize("hi", "English")
        self.assertEqual(ctx.exception.code, "provider_auth")

    def test_stt_segments_shape(self):
        seen = {}

        class Transcriptions:
            def create(self, **kw):
                seen.update(kw)
                return SimpleNamespace(duration=3.0, segments=[SimpleNamespace(start=0.0, end=1.5, text=" Hi there "),
                                                              SimpleNamespace(start=1.5, end=3.0, text="Bye")])
        client = SimpleNamespace(audio=SimpleNamespace(transcriptions=Transcriptions()))
        out = OpenAISTTProvider("k", client=client).transcribe(b"audio", "Bangla")
        self.assertEqual(out, [(0.0, 1.5, "Hi there"), (1.5, 3.0, "Bye")])
        self.assertEqual((seen["response_format"], seen["language"]), ("verbose_json", "bn"))
        self.assertEqual(seen["timestamp_granularities"], ["segment"])

    def test_stt_none_segments_is_error(self):
        class Transcriptions:
            def create(self, **kw):
                return SimpleNamespace(segments=None)
        client = SimpleNamespace(audio=SimpleNamespace(transcriptions=Transcriptions()))
        with self.assertRaises(ProviderUnavailable):
            OpenAISTTProvider("k", client=client).transcribe(b"a", "English")

    def test_sdk_import_only_inside_adapter_files(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
        offenders = []
        for path in list((root / "media" / "video").glob("*.py")) + list((root / "providers").glob("video_*.py")) \
                + list((root / "providers").glob("tts_fake.py")) + list((root / "providers").glob("stt_fake.py")):
            text = path.read_text(encoding="utf-8")
            if ("import openai" in text or "from openai" in text) and path.name != "video_openai.py":
                offenders.append(path.name)
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
