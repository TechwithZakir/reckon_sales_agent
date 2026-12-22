import unittest

from media_world import World

from reckon_sales_agent.contracts.errors import ProviderRejected, ProviderUnavailable
from reckon_sales_agent.contracts.media import MediaGenerationRequest
from reckon_sales_agent.media import runlog
from reckon_sales_agent.media.brand import fake_only_warning, is_claude_drawn
from reckon_sales_agent.media.fake_llm import FakeLLM
from reckon_sales_agent.providers.media.factory import build_image_provider
from reckon_sales_agent.providers.media.fake import make_png
from reckon_sales_agent.providers.media.image_claude_svg import ClaudeSvgImageProvider
from reckon_sales_agent.providers.media.registry import SEED_MODELS
from reckon_sales_agent.providers.media.render_svg import SIZES

GOOD = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#0b78ab"/></svg>'


def drawer(calls):
    def draw(svg, width, height):
        calls.append((svg, width, height))
        return make_png(width // 20, height // 20, (11, 120, 171))
    return draw


class ProviderTests(unittest.TestCase):
    def test_draws_the_sanitised_svg_at_the_size_of_the_shape(self):
        calls = []
        provider = ClaudeSvgImageProvider(render=drawer(calls), designer=lambda *a: GOOD)
        result = provider.generate("A banner", "1.91:1", [])
        self.assertTrue(result.data.startswith(b"\x89PNG"))
        self.assertEqual((result.provider, result.mime_type), ("anthropic", "image/png"))
        svg, width, height = calls[0]
        self.assertEqual((width, height), SIZES["1.91:1"])
        self.assertIn('width="1200"', svg)

    def test_an_unsafe_drawing_is_never_rendered(self):
        calls = []
        evil = GOOD.replace("<rect", '<image href="https://evil.example/x.png"/><rect')
        provider = ClaudeSvgImageProvider(render=drawer(calls), designer=lambda *a: evil)
        with self.assertRaises(ProviderUnavailable) as caught:
            provider.generate("A banner", "1:1", [])
        self.assertEqual(calls, [])
        self.assertNotIn("evil.example", str(caught.exception) + caught.exception.detail)

    def test_not_bound_to_an_ai_is_a_setup_problem(self):
        with self.assertRaises(ProviderRejected) as caught:
            ClaudeSvgImageProvider(render=drawer([])).generate("A banner", "1:1", [])
        self.assertEqual(caught.exception.code, "provider_auth")

    def test_bangla_without_a_font_stops_with_a_plain_message(self):
        bangla = GOOD.replace("</svg>", '<text x="1" y="5">বাংলা</text></svg>')
        no_font = ClaudeSvgImageProvider(render=drawer([]), designer=lambda *a: bangla, fonts_ok=lambda: False)
        with self.assertRaises(ProviderRejected) as caught:
            no_font.generate("A banner", "1:1", [])
        self.assertIn("Bangla font", str(caught.exception))
        calls = []
        ok = ClaudeSvgImageProvider(render=drawer(calls), designer=lambda *a: bangla, fonts_ok=lambda: True)
        ok.generate("A banner", "1:1", [])
        self.assertEqual(len(calls), 1)

    def test_a_renderer_that_returns_junk_is_an_error(self):
        provider = ClaudeSvgImageProvider(render=lambda *a: b"nope", designer=lambda *a: GOOD)
        with self.assertRaises(ProviderUnavailable):
            provider.generate("A banner", "1:1", [])

    def test_font_check_looks_at_file_names_only(self):
        import tempfile
        from pathlib import Path

        from reckon_sales_agent.providers.media.render_svg import bangla_font_available

        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(bangla_font_available((tmp,)))
            (Path(tmp) / "unifont.ttf").write_bytes(b"x")
            self.assertFalse(bangla_font_available((tmp,)))
            (Path(tmp) / "NotoSansBengali-Regular.ttf").write_bytes(b"x")
            self.assertTrue(bangla_font_available((tmp,)))

    def test_seed_entry_and_factory(self):
        entry = next(e for e in SEED_MODELS if e.spec.provider == "anthropic")
        self.assertEqual((entry.key, entry.supports_reference), ("anthropic/claude-svg-designer", False))
        self.assertGreater(entry.price_per_image(), 0)
        provider = build_image_provider(entry, lambda key: "")
        self.assertIsInstance(provider, ClaudeSvgImageProvider)
        self.assertNotIn("key", repr(provider).lower())


class RetryTests(unittest.TestCase):
    def test_a_refused_drawing_is_asked_for_once_more_and_the_reason_is_logged(self):
        answers = ['<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>', GOOD]
        asked = []
        provider = ClaudeSvgImageProvider(render=drawer([]), designer=lambda *a: asked.append(1) or answers.pop(0))
        store = runlog.BufferStore()
        rec = runlog.RunRecorder(store, "acme", "Media Generation Job", "J1")
        with runlog.run_scope(rec):
            result = provider.generate("A banner", "1:1", [])
        self.assertEqual((len(asked), result.data[:4]), (2, b"\x89PNG"))
        steps = [s for s in store.steps("acme", "Media Generation Job", "J1") if s.title == "The AI drawing was refused"]
        self.assertEqual(len(steps), 1)
        self.assertIn("not allowed", steps[0].detail)

    def test_two_refusals_in_a_row_fail_plainly(self):
        asked = []
        evil = '<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>'
        provider = ClaudeSvgImageProvider(render=drawer([]), designer=lambda *a: asked.append(1) or evil)
        with self.assertRaises(ProviderUnavailable) as caught:
            provider.generate("A banner", "1:1", [])
        self.assertEqual(len(asked), 2)
        self.assertIn("could not be used", caught.exception.message_for_user)


class HelperTests(unittest.TestCase):
    def test_fake_only_warning(self):
        self.assertTrue(fake_only_warning(["fake"]))
        self.assertTrue(fake_only_warning(["Fake", "fake"]))
        self.assertEqual(fake_only_warning([]), "")
        self.assertEqual(fake_only_warning(["fake", "anthropic"]), "")

    def test_only_the_claude_drawn_entry_is_claude_drawn(self):
        flags = {e.key: is_claude_drawn(e) for e in SEED_MODELS}
        self.assertEqual([k for k, v in flags.items() if v], ["anthropic/claude-svg-designer"])


class ServiceTests(unittest.TestCase):
    """The whole job with no image key: the Company's AI draws, the server renders, the check and the save run as usual."""

    def setUp(self):
        self.calls = []
        self.llm = FakeLLM()
        self.w = World(llm=self.llm)
        self.addCleanup(self.w.cleanup)
        self.svc = self.w.service
        self.svc.provider_factory = lambda entry: ClaudeSvgImageProvider(entry.spec.model, entry.price_per_image(),
                                                                         render=drawer(self.calls), fonts_ok=lambda: True)
        # Only the Claude-drawn service is ready here (no OpenAI or Gemini key): it must be chosen, not the first listed.
        self.svc.provider_ready = lambda entry, company, language: entry.spec.provider == "anthropic"

    def make(self, **kw):
        ref = self.svc.create_generation("acme", "usr@acme", MediaGenerationRequest(brief="Spring sale banner", **kw))
        self.w.run_queue()
        return ref

    def test_job_uses_the_claude_drawn_service_when_it_is_the_only_one_ready(self):
        ref = self.make()
        job = self.w.repo.jobs[ref.job_id]
        self.assertEqual((job["status"], job["provider"], job["model"]), ("needs_review", "anthropic", "claude-svg-designer"))
        self.assertEqual(len(self.calls), 1)
        self.assertIn("svg-designer@1.0.0#", job["skill_pins"])
        designer_calls = [c for c in self.llm.calls if "Canvas:" in c["user"]]
        self.assertEqual(len(designer_calls), 1)
        self.assertIn("<<<DATA", designer_calls[0]["user"])            # the brief reaches the model only as quoted data
        self.assertIn("Spring sale banner", designer_calls[0]["user"])

    def test_no_prompt_engineer_call_and_no_flat_picture_price(self):
        ref = self.make()
        job = self.w.repo.jobs[ref.job_id]
        engineer_calls = [c for c in self.llm.calls if "Canvas:" not in c["user"]]
        self.assertEqual(engineer_calls, [])                           # the picture-description step is skipped
        self.assertEqual(job["actual_cost"], 0.0)                      # the real cost is the AI call, counted from tokens

    def test_the_designer_call_is_counted_like_any_other_ai_call(self):
        taken = []
        self.svc.ai_quota = lambda company: taken.append(company) or True
        self.make()
        self.assertGreaterEqual(len(taken), 1)                         # the drawing step (the prompt step is skipped)

    def test_ai_off_means_a_plain_failure_not_a_fake_picture(self):
        w = World(llm=None)
        self.addCleanup(w.cleanup)
        w.service.provider_factory = self.svc.provider_factory
        w.service.provider_ready = self.svc.provider_ready
        ref = w.service.create_generation("acme", "usr@acme", MediaGenerationRequest(brief="Spring sale banner"))
        w.run_queue()
        self.assertNotEqual(w.repo.jobs[ref.job_id]["status"], "needs_review")
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
