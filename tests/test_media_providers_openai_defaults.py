"""OpenAI media defaults: current model ids, retirement dates, key lookup and the fake-provider rule."""
import unittest
from datetime import date
from unittest import mock

from reckon_sales_agent.contracts.providers import ProviderCapability
from reckon_sales_agent.providers import video_registry as vr
from reckon_sales_agent.providers.media import registry as ir
from reckon_sales_agent.providers.media.keys import make_conf_get
from reckon_sales_agent.providers.media.routing import RouteRequest, route


class ImageDefaultsTests(unittest.TestCase):
    def test_seeds_use_current_openai_models_only(self):
        keys = {e.key for e in ir.SEED_MODELS}
        self.assertIn("openai/gpt-image-2.6-flare", keys)
        self.assertIn("openai/gpt-image-2.6-sunburst", keys)
        self.assertFalse({"openai/gpt-image-1", "openai/gpt-image-1.5"} & keys)

    def test_openai_is_the_standard_pick_and_fake_ignores_the_allowlist(self):
        reg = ir.merge_registry([])
        dec = route(reg, RouteRequest(company="C", tier="standard", allowed_providers=frozenset({"openai"})))
        self.assertEqual(dec.primary.key, "openai/gpt-image-2.6-flare")
        dec = route(reg, RouteRequest(company="C", allowed_providers=frozenset({"openai"}), allow_fake=True,
                                      exclude=frozenset({"openai/gpt-image-2.6-flare", "openai/gpt-image-2.6-sunburst", "gemini/gemini-2.5-flash-image"})))
        self.assertEqual(dec.primary.spec.provider, "fake")


class VoiceRetirementTests(unittest.TestCase):
    def _route(self, capability, language, today):
        with mock.patch.object(vr, "date") as d:
            d.today.return_value = today
            d.side_effect = date
            return vr.route_video(list(vr.SEED_VIDEO_MODELS), vr.VideoRouteRequest(
                company="C", capability=capability, language=language))

    def test_openai_voice_until_the_shutdown_then_google(self):
        self.assertEqual(self._route(ProviderCapability.TTS, "English", date(2026, 12, 15)).primary.spec.provider, "openai")
        after = self._route(ProviderCapability.TTS, "English", date(2027, 1, 6)).primary.spec.provider
        self.assertEqual(after, "google")

    def test_bangla_voice_is_google(self):
        self.assertEqual(self._route(ProviderCapability.TTS, "Bangla", date(2026, 12, 15)).primary.spec.provider, "google")

    def test_transcription_prefers_gpt_transcribe_and_drops_whisper_on_shutdown(self):
        self.assertEqual(self._route(ProviderCapability.STT, "English", date(2026, 12, 15)).primary.spec.model, "gpt-transcribe")
        models = {e.spec.model for e in vr.SEED_VIDEO_MODELS if e.key not in vr.RETIRES_ON or date(2027, 2, 26) < vr.RETIRES_ON[e.key]}
        self.assertNotIn("whisper-1", models)

    def test_the_only_video_vendors_are_the_test_one_google_and_our_own_slides(self):
        video = [e for e in vr.SEED_VIDEO_MODELS if e.capability == ProviderCapability.VIDEO]
        self.assertEqual(sorted(e.spec.provider for e in video), ["fake", "google", "reckon"])      # reckon = animated slides drawn by the server, no outside vendor


class KeyLookupTests(unittest.TestCase):
    def test_site_config_wins_then_platform_settings(self):
        get = make_conf_get(lambda k: "site" if k == "rsa_openai_api_key" else "", lambda f: "platform")
        self.assertEqual(get("rsa_openai_api_key"), "site")
        get = make_conf_get(lambda k: "", lambda f: "platform" if f == "openai_api_key" else "")
        self.assertEqual(get("rsa_openai_api_key"), "platform")
        self.assertEqual(get("rsa_gemini_api_key"), "")


if __name__ == "__main__":
    unittest.main()
