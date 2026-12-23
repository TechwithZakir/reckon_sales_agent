"""Animated-slide videos: the safe scene templates, the planner, the clip maker and the service routing (no browser,
no paid call: fake writer, fake drawer, fake FFmpeg)."""

import os
import unittest
from pathlib import Path

from test_video_service import Base, req
from video_world import VideoWorld

from reckon_sales_agent.contracts.errors import ProviderUnavailable, ValidationFailed
from reckon_sales_agent.contracts.video import VideoRequest
from reckon_sales_agent.media.brand import BrandRules
from reckon_sales_agent.media.skills import SkillRegistry
from reckon_sales_agent.media.video import ffmpeg as ff
from reckon_sales_agent.media.video import html_scenes as hs
from reckon_sales_agent.media.video import html_storyboard as hsb
from reckon_sales_agent.media.video.fake_llm import FakeStoryboardLLM
from reckon_sales_agent.media.video.html_clip import make_html_clip
from reckon_sales_agent.media.video.service import HTML_VIDEO_KEY
from reckon_sales_agent.providers.media import render_html_video as rhv
from reckon_sales_agent.providers.video_fake import make_fake_clip
from reckon_sales_agent.providers.video_html import HtmlSceneVideoProvider

SK = SkillRegistry()
EVIL = '</style><script>alert(1)</script><img src="http://evil.test/x"> "quote" & <b>bold</b>'


def request(seconds=15, **kw):
    return VideoRequest(brief="Spring sale starts Friday. Save on every shoe. Visit our shop today.",
                        target_seconds=seconds, **kw)


class SceneTemplateTests(unittest.TestCase):
    def test_spec_round_trip_through_the_readable_lines(self):
        spec = hs.make_spec("bullets", "Why us", "Fast and fair", ["One", "Two", "Three", "Four", "Five"], colours=["#112233"])
        self.assertEqual(len(spec.items), hs.MAX_ITEMS)
        back = hs.prompt_to_spec(hs.spec_to_prompt(spec))
        self.assertEqual(back, spec)

    def test_an_edited_or_odd_description_still_shows_its_words(self):
        spec = hs.prompt_to_spec("Just a plain sentence about shoes")
        self.assertEqual((spec.layout, spec.headline), ("title", "Just a plain sentence about shoes"))
        self.assertEqual(hs.prompt_to_spec("Layout: nonsense\nHeadline: Hi").layout, "title")

    def test_hostile_text_is_escaped_and_the_page_is_safe(self):
        spec = hs.make_spec("bullets", EVIL, EVIL, [EVIL, EVIL])
        page = hs.build_scene_html(spec, hs.palette_for(["#102030"]), 1280, 720, 5, 1.0)
        hs.check_page(page)
        low = page.lower()
        for bad in ("<script", "<img", "<b>"):
            self.assertNotIn(bad, low)
        self.assertIn("&quot;quote&quot;", page)

    def test_check_page_refuses_script_links_and_outside_loads(self):
        for bad in ("<script>x</script>", "<a href='x'>", "<link rel=x>", "<div style='background:url(x)'>", "<style>@import 'x'</style>"):
            with self.assertRaises(ValidationFailed):
                hs.check_page("<html>" + bad)

    def test_only_checked_hex_colours_are_used_and_text_stays_readable(self):
        self.assertEqual(hs.valid_colours(["red", "#12", "#ABCDEF", "#abc", "url(x)"]), ("#ABCDEF", "#ABC"))
        pal = hs.palette_for(["#000000", "#010101"])          # accent too dark on the background: replaced
        self.assertGreaterEqual(hs.contrast(pal.background, pal.accent), 3.0)
        self.assertGreaterEqual(hs.contrast(pal.background, pal.text), 4.5)
        self.assertEqual(hs.palette_for(["not a colour"]).background, hs.DEFAULT_COLOURS[0])

    def test_limits_on_frames_and_scene_length(self):
        self.assertEqual(hs.frame_count(5), 100)
        with self.assertRaises(ValidationFailed):
            hs.frame_count(10.5)
        with self.assertRaises(ValidationFailed):
            hs.frame_count(0)
        self.assertLessEqual(hs.frame_count(hs.MAX_SCENE_SECONDS), hs.MAX_FRAMES_PER_SCENE)
        hs.check_job_frames([5] * 6)
        with self.assertRaises(ValidationFailed):
            hs.check_job_frames([10] * 7)

    def test_empty_scene_is_refused_and_long_text_is_cut(self):
        with self.assertRaises(ValidationFailed):
            hs.make_spec("title", "", "")
        self.assertEqual(len(hs.make_spec("title", "x" * 500).headline), hs.LIMITS["headline"])

    def test_every_layout_draws_at_every_time_and_shape(self):
        for layout in hs.LAYOUTS:
            spec = hs.make_spec(layout, "Big news", "More words here", ["a", "b"], "24/7", "support", "example.com")
            for (w, h) in hs.SHAPES.values():
                for t in (0, 0.5, 2.5, 5):
                    hs.check_page(hs.build_scene_html(spec, hs.palette_for([]), w, h, 5, t))

    def test_bangla_text_is_kept(self):
        spec = hs.make_spec("title", "বসন্তের ছাড় শুরু শুক্রবার")
        self.assertIn("বসন্তের", hs.build_scene_html(spec, hs.palette_for([]), 720, 1280, 5, 1))


class PlannerTests(unittest.TestCase):
    def test_slides_for_every_preset(self):
        for seconds, scenes in ((10, 2), (15, 3), (20, 4), (30, 6)):
            result = hsb.create_html_storyboard(SK, request(seconds), None, FakeStoryboardLLM())
            self.assertTrue(result.used_llm, seconds)
            self.assertEqual(len(result.storyboard.scenes), scenes)
            self.assertEqual(hs.prompt_to_spec(result.storyboard.scenes[-1].visual_prompt).layout, "cta")

    def test_brand_colours_travel_in_the_scene_description(self):
        rules = BrandRules(colours=["#0A1B2C", "#FFAA00"])
        board = hsb.create_html_storyboard(SK, request(), rules, FakeStoryboardLLM()).storyboard
        self.assertEqual(hs.prompt_to_spec(board.scenes[0].visual_prompt).colours, ("#0A1B2C", "#FFAA00"))

    def test_bad_answers_fall_back_to_a_plain_plan_with_a_note(self):
        result = hsb.create_html_storyboard(SK, request(), None, FakeStoryboardLLM([{"x": 1}, {"title": "t", "scenes": []}]))
        self.assertFalse(result.used_llm)
        self.assertIn("simple plan", result.note)
        self.assertEqual(len(result.storyboard.scenes), 3)

    def test_markup_from_the_model_is_stripped_before_it_reaches_a_scene(self):
        reply = {"title": "t", "scenes": [{"layout": "title", "headline": EVIL, "seconds": 5, "narration": "Hi."}
                                          for _ in range(3)]}
        board = hsb.create_html_storyboard(SK, request(), None, FakeStoryboardLLM([reply])).storyboard
        for scene in board.scenes:
            self.assertNotIn("<", scene.visual_prompt)

    def test_no_model_means_the_plain_plan_without_a_note(self):
        result = hsb.create_html_storyboard(SK, request(), None, None)
        self.assertFalse(result.used_llm)
        self.assertEqual(result.note, "")


class ClipMakerTests(unittest.TestCase):
    def setUp(self):
        self.w = VideoWorld()
        self.addCleanup(self.w.cleanup)

    def test_frames_are_drawn_encoded_and_the_folder_is_removed(self):
        seen = {}

        def render(page, times, width, height, folder):
            seen.update(folder=folder, count=len(times), size=(width, height), last=page(times[-1]))
            self.assertTrue(Path(folder).exists())
            return len(times)

        def encode(folder, fps, seconds):
            seen["fps"], seen["seconds"] = fps, seconds
            return make_fake_clip(seconds, 720, 1280)

        data = make_html_clip("Layout: title\nHeadline: Hello", 5.0, "9:16", render=render, encode=encode,
                              workspaces=self.w.workspaces)
        self.assertTrue(data.startswith(b"RSAFAKEVIDEO1"))
        self.assertEqual((seen["count"], seen["size"], seen["fps"]), (100, (720, 1280), 20))
        self.assertIn("Hello", seen["last"])
        self.assertFalse(os.path.exists(seen["folder"]))

    def test_a_failed_drawing_still_removes_the_folder(self):
        seen = {}

        def render(page, times, width, height, folder):
            seen["folder"] = folder
            raise ProviderUnavailable("boom", "x")

        with self.assertRaises(ProviderUnavailable):
            make_html_clip("Headline: Hi", 5.0, "16:9", render=render, encode=lambda *a: b"", workspaces=self.w.workspaces)
        self.assertFalse(os.path.exists(seen["folder"]))

    def test_shape_and_length_limits(self):
        for seconds, shape in ((11, "9:16"), (5, "1.91:1"), (0, "1:1")):
            with self.assertRaises(ValidationFailed):
                make_html_clip("Headline: Hi", seconds, shape, render=lambda *a: 0, encode=lambda *a: b"",
                               workspaces=self.w.workspaces)

    def test_provider_rejects_bad_input_and_returns_the_clip(self):
        provider = HtmlSceneVideoProvider(lambda p, s, a: b"clip")
        self.assertEqual(provider.generate_scene("Headline: Hi", 5, "9:16", [])[0], b"clip")
        for args in (("", 5, "9:16"), ("Headline: Hi", 5, "1.91:1"), ("Headline: Hi", 0, "9:16")):
            with self.assertRaises(ValidationFailed):
                provider.generate_scene(*args, [])
        self.assertEqual(provider.estimate_cost(10, "9:16", "economy"), 0.0)

    def test_the_frame_encoder_command_is_a_fixed_safe_list(self):
        cfg = ff.FFmpegConfig("/usr/bin/ffmpeg", "/usr/bin/ffprobe")
        args = ff.build_frames_args(cfg, 20, "clip.mp4", 5.0)
        self.assertIn("-protocol_whitelist", args)
        self.assertEqual(args[args.index("-i") + 1], "frame-%05d.jpg")
        self.assertEqual(args[-1], "clip.mp4")
        with self.assertRaises(ValidationFailed):
            ff.build_frames_args(cfg, 500, "clip.mp4", 5.0)
        with self.assertRaises(ValidationFailed):
            ff.build_frames_args(cfg, 20, "../clip.mp4", 5.0)

    def test_the_renderer_is_not_ready_without_a_browser_and_refuses_too_many_frames(self):
        old = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
        self.addCleanup(lambda: os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None) if old is None
                        else os.environ.__setitem__("PLAYWRIGHT_BROWSERS_PATH", old))
        with self.assertRaises(Exception) as ctx:
            rhv.render_frames(lambda t: "", [0.0] * (rhv.MAX_FRAMES + 1), 720, 720, Path("."))
        self.assertIn("too long", str(ctx.exception))


class ServiceTests(Base):
    video_price = 0.0

    def setUp(self):
        super().setUp()
        self.svc.settings.html_video_ready = True
        self.svc.settings.html_bangla_ready = True

    def test_economy_requests_are_planned_as_slides_and_run_to_review(self):
        ref = self.finished(provider_tier="economy", with_voiceover=False, with_subtitles=False)
        job = self.w.vrepo.jobs[ref.job_id]
        self.assertEqual(job["video_model"], HTML_VIDEO_KEY)
        first = self.w.vrepo.scenes(ref.job_id)[0]
        self.assertTrue(first["visual_prompt"].startswith("Layout:"))
        self.assertEqual(self.w.vrepo.get_job(ref.job_id)["status"], "needs_review")

    def test_without_a_browser_the_slide_service_is_not_used(self):
        self.svc.settings.html_video_ready = False
        ref = self.create(provider_tier="economy")
        self.assertNotEqual(self.w.vrepo.jobs[ref.job_id]["video_model"], HTML_VIDEO_KEY)

    def test_bangla_needs_a_bangla_font(self):
        self.svc.settings.html_bangla_ready = False
        ref = self.create(provider_tier="economy", language="Bangla", with_voiceover=False)
        self.assertNotEqual(self.w.vrepo.jobs[ref.job_id]["video_model"], HTML_VIDEO_KEY)
        self.svc.settings.html_bangla_ready = True
        ref = self.create(provider_tier="economy", language="Bangla", with_voiceover=False)
        self.assertEqual(self.w.vrepo.jobs[ref.job_id]["video_model"], HTML_VIDEO_KEY)

    def test_one_animated_video_at_a_time_per_company(self):
        first = self.create(provider_tier="economy", with_voiceover=False, with_subtitles=False)
        second = self.create(provider_tier="economy", with_voiceover=False, with_subtitles=False)
        self.approve(first)                                   # queued, not run yet
        with self.assertRaises(ValidationFailed) as ctx:
            self.approve(second)
        self.assertIn("Another animated video", ctx.exception.message_for_user)
        self.run_all()                                        # the first finishes; now the second may start
        self.approve(second)

    def test_another_company_is_not_blocked(self):
        first = self.create(provider_tier="economy", with_voiceover=False, with_subtitles=False)
        self.approve(first)
        other = self.svc.create_storyboard("beta", "usr@beta", req(provider_tier="economy", with_voiceover=False,
                                                                 with_subtitles=False))
        self.assertEqual(self.w.vrepo.jobs[other.job_id]["company"], "beta")
        self.assertFalse(self.svc._html_busy("beta", other.job_id))


if __name__ == "__main__":
    unittest.main()
