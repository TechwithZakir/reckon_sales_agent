"""Real-media mode of the fakes, failure diagnostics, FFmpeg argument review, subtitle capability probe."""
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path

from test_video_service import MGR, Base

from reckon_sales_agent.contracts.errors import ProviderUnavailable, ValidationFailed
from reckon_sales_agent.contracts.providers import ProviderCapability
from reckon_sales_agent.media.video import ffmpeg as ff
from reckon_sales_agent.media.video.fake_runner import FakeRunner
from reckon_sales_agent.providers.stt_fake import FakeSTTProvider
from reckon_sales_agent.providers.tts_fake import (
    FakeTTSProvider,
    duration_for,
    make_real_wav,
    parse_wav,
)
from reckon_sales_agent.providers.video_factory import build_video_provider
from reckon_sales_agent.providers.video_fake import MAGIC, FakeVideoProvider
from reckon_sales_agent.providers.video_registry import SEED_VIDEO_MODELS
from reckon_sales_agent.storage.workspace import WorkspaceManager

CFG = ff.FFmpegConfig("/usr/bin/ffmpeg", "/usr/bin/ffprobe")


class TestClipTests(unittest.TestCase):
    def test_arguments_are_a_fixed_real_mp4_recipe(self):
        args = ff.build_test_clip_args(CFG, "clip.mp4", 720, 1280, 3)
        self.assertEqual(args[0], "/usr/bin/ffmpeg")
        self.assertEqual(args.count("lavfi"), 2)
        self.assertIn("testsrc=size=720x1280:rate=15:duration=3.000", args)
        self.assertIn("libx264", args)
        self.assertIn("yuv420p", args)
        self.assertIn("aac", args)
        self.assertEqual(args[-1], "clip.mp4")
        self.assertEqual(args[args.index("-fs") + 1], str(CFG.max_output_bytes))

    def test_bad_numbers_and_names_refused(self):
        for bad in (0, 99, 1e9, float("nan"), True, "5;x"):
            with self.assertRaises(ValidationFailed):
                ff.build_test_clip_args(CFG, "clip.mp4", 720, 1280, bad)
        with self.assertRaises(ValidationFailed):
            ff.build_test_clip_args(CFG, "../clip.mp4", 720, 1280, 3)
        with self.assertRaises(ValidationFailed):
            ff.build_test_clip_args(CFG, "clip.mp4", "720", 1280, 3)

    def test_make_test_clip_returns_bytes_and_removes_its_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspaces, runner = WorkspaceManager(tmp), FakeRunner()
            data = ff.make_test_clip(CFG, runner, workspaces, 720, 1280, 2.5)
            self.assertGreater(len(data), 1024)
            self.assertEqual(workspaces.list_job_ids(), [])
            self.assertEqual(len(runner.calls), 1)

    def test_make_test_clip_failure_is_typed_scrubbed_and_cleaned(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspaces = WorkspaceManager(tmp)

            class Bad(FakeRunner):
                def run(self, args, cwd, timeout):
                    return ff.RunResult(1, "", f"cannot open {cwd}/clip.mp4: nope")
            with self.assertRaises(ProviderUnavailable) as ctx:
                ff.make_test_clip(CFG, Bad(), workspaces, 720, 1280, 2)
            self.assertNotIn(tmp, ctx.exception.technical_detail)
            self.assertIn("test clip", ctx.exception.technical_detail)
            self.assertEqual(workspaces.list_job_ids(), [])


class FakeProviderModeTests(unittest.TestCase):
    def test_default_stays_placeholder_and_maker_switches_to_real(self):
        plain = FakeVideoProvider().generate_scene("A shoe", 3, "9:16", [])[0]
        self.assertTrue(plain.startswith(MAGIC))
        seen = []
        maker = lambda seconds, w, h: seen.append((seconds, w, h)) or b"REALMP4"      # noqa: E731
        real = FakeVideoProvider(clip_maker=maker).generate_scene("A shoe", 3, "9:16", [])[0]
        self.assertEqual((real, seen), (b"REALMP4", [(3, 720, 1280)]))

    def test_real_wav_is_a_valid_proportional_wav_with_text_for_the_fake_stt(self):
        short, long_ = "Buy now.", "Buy now. " * 8
        a, b = make_real_wav(duration_for(short), short), make_real_wav(duration_for(long_), long_)
        with wave.open(io.BytesIO(a)) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, 16000))
            self.assertAlmostEqual(w.getnframes() / 16000, duration_for(short), places=2)
        self.assertGreater(len(b), len(a))
        seconds, text = parse_wav(b)
        self.assertAlmostEqual(seconds, duration_for(long_), places=2)
        self.assertEqual(text, long_)
        self.assertTrue(FakeSTTProvider().transcribe(b, "English"))

    def test_tts_real_media_flag_and_default(self):
        text = "Spring sale starts Friday."
        real = FakeTTSProvider(real_media=True).synthesize(text, "English")[0]
        old = FakeTTSProvider().synthesize(text, "English")[0]
        self.assertIsNotNone(wave.open(io.BytesIO(real)))
        self.assertAlmostEqual(parse_wav(old)[0], parse_wav(real)[0], places=2)

    def test_factory_passes_the_modes_through(self):
        entries = {e.capability: e for e in SEED_VIDEO_MODELS if e.spec.provider == "fake"}
        provider = build_video_provider(entries[ProviderCapability.VIDEO], lambda k: "",
                                        clip_maker=lambda *a: b"X")
        self.assertEqual(provider.generate_scene("A shoe", 2, "1:1", [])[0], b"X")
        self.assertTrue(build_video_provider(entries[ProviderCapability.TTS], lambda k: "", real_media=True).real_media)
        self.assertFalse(build_video_provider(entries[ProviderCapability.TTS], lambda k: "").real_media)


class ScrubTests(unittest.TestCase):
    def test_paths_control_characters_and_length(self):
        text = ("\x1b[31mError\x00 /srv/bench/sites/x/scratch/job1/norm-01.mp4: bad\n"
                "C:\\Users\\bob\\scratch\\a.mp4 and /usr/bin/ffmpeg failed " + "z" * 5000)
        out = ff.scrub_detail(text, workdir="/srv/bench/sites/x/scratch/job1", binaries=("/usr/bin/ffmpeg",))
        self.assertLessEqual(len(out), 1500)
        short = ff.scrub_detail(text[:200], workdir="/srv/bench/sites/x/scratch/job1", binaries=("/usr/bin/ffmpeg",))
        for leak in ("/srv", "bench", "bob", "\x1b", "\x00", "/usr/bin"):
            self.assertNotIn(leak, short)
        self.assertIn("<scratch>/norm-01.mp4", short)

    def test_tail_is_kept_not_head(self):
        out = ff.scrub_detail("A" * 3000 + "THE REAL ERROR")
        self.assertTrue(out.endswith("THE REAL ERROR"))
        self.assertEqual(ff.scrub_detail(""), "")


class AssemblerDiagnosticTests(unittest.TestCase):
    def setUp(self):
        ff._FILTER_CACHE.clear()

    def test_failed_step_carries_step_name_and_clean_tail(self):
        from test_video_ffmpeg import make_dir_with_clips
        tmp, root = make_dir_with_clips()
        self.addCleanup(tmp.cleanup)

        class Noisy(FakeRunner):
            def run(self, args, cwd, timeout):
                if args[-1] == "norm-02.mp4":
                    self.calls.append(list(args))
                    return ff.RunResult(1, "", f"{cwd}/scene-02.mp4: Invalid data found when processing input")
                return super().run(args, cwd, timeout)
        plan = ff.AssemblyPlan(clips=[("scene-01.mp4", 3.0), ("scene-02.mp4", 4.0)], width=720, height=1280,
                               output="out.mp4")
        with self.assertRaises(ProviderUnavailable) as ctx:
            ff.Assembler(CFG, Noisy(), ff.MemoryRenderLock(), root).assemble(plan, "j")
        detail = ctx.exception.technical_detail
        self.assertIn("normalize scene 2", detail)
        self.assertIn("Invalid data found", detail)
        self.assertNotIn(str(root), detail)
        self.assertNotIn("Invalid data", str(ctx.exception.message_for_user))

    def test_missing_subtitles_filter_means_soft_track_without_trying_burn(self):
        from test_video_ffmpeg import make_dir_with_clips
        tmp, root = make_dir_with_clips()
        self.addCleanup(tmp.cleanup)
        (root / "subs.srt").write_text("1\n00:00:00,000 --> 00:00:02,000\nHi\n")
        runner = FakeRunner(filters_text=" ... scale   V->V   Scale.\n")
        plan = ff.AssemblyPlan(clips=[("scene-01.mp4", 3.0)], width=720, height=1280, output="out.mp4",
                               subtitles="subs.srt")
        asm = ff.Assembler(CFG, runner, ff.MemoryRenderLock(), root)
        asm.assemble(plan, "j")
        self.assertFalse(any(a.startswith("subtitles=") for call in runner.calls for a in call))
        self.assertTrue(any("mov_text" in c for c in runner.calls))
        asm.assemble(plan, "j")                                         # probed once per binary
        self.assertEqual(sum("-filters" in c for c in runner.calls), 1)

    def test_filter_probe_detects_libass(self):
        asm = ff.Assembler(CFG, FakeRunner(), ff.MemoryRenderLock(), Path("."))
        self.assertTrue(asm.can_burn_subtitles())

    def test_filter_probe_failure_means_no_burn(self):
        class Dead(FakeRunner):
            def run(self, args, cwd, timeout):
                return ff.RunResult(127, "", "not found")
        self.assertFalse(ff.Assembler(CFG, Dead(), ff.MemoryRenderLock(), Path(".")).can_burn_subtitles())


class ArgumentReviewTests(unittest.TestCase):
    def test_encoder_threads_are_an_output_option(self):
        for args in (ff.build_normalize_args(CFG, "a.mp4", "o.mp4", 720, 1280, 3),
                     ff.build_concat_args(CFG, "c.txt", "o.mp4"),
                     ff.build_audio_mix_args(CFG, "a.mp4", "a.wav", "o.mp4", 5),
                     ff.build_burn_subtitles_args(CFG, "a.mp4", "s.srt", "o.mp4")):
            self.assertEqual(args.count("-threads"), 2)                  # decoder side and encoder side
            self.assertEqual(args[args.index("-fs") - 2], "-threads")

    def test_audio_mix_is_bounded_and_picture_decides_length(self):
        args = ff.build_audio_mix_args(CFG, "a.mp4", "v.wav", "o.mp4", 12)
        self.assertIn("apad", args)
        self.assertIn("-shortest", args)
        self.assertEqual(args[args.index("-t") + 1], "12.000")
        self.assertGreater(args.index("-t"), max(i for i, a in enumerate(args) if a == "-i"))   # an output option
        for bad in (0, -1, float("inf"), "9"):
            with self.assertRaises(ValidationFailed):
                ff.build_audio_mix_args(CFG, "a.mp4", "v.wav", "o.mp4", bad)

    def test_options_precede_their_files(self):
        args = ff.build_concat_args(CFG, "c.txt", "o.mp4")
        self.assertLess(args.index("-safe"), args.index("-i"))
        self.assertLess(args.index("-protocol_whitelist"), args.index("-i"))
        soft = ff.build_soft_subtitles_args(CFG, "a.mp4", "s.srt", "o.mp4")
        self.assertLess(soft.index("mov_text"), soft.index("-fs"))


class ServiceDiagnosticTests(Base):
    def test_failed_render_stores_detail_but_never_returns_it(self):
        self.w.runner.fail_on = {"norm-01.mp4"}
        ref = self.started()
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        stored = self.w.vrepo.jobs[ref.job_id]
        self.assertIn("normalize scene 1", stored["technical_detail"])
        self.assertIn("fake failure", stored["technical_detail"])
        shown = self.job(ref)
        self.assertNotIn("technical", json.dumps(shown, default=str).lower())
        self.assertNotIn("fake failure", json.dumps(shown, default=str))
        self.assertNotIn(self.w.workspaces.scratch_root.as_posix() if hasattr(self.w.workspaces, "scratch_root") else "\0",
                         stored["technical_detail"])

    def test_retry_clears_the_detail(self):
        self.w.runner.fail_on = {"norm-01.mp4"}
        ref = self.started()
        self.run_all()
        self.w.runner.fail_on = set()
        self.svc.retry_job("acme", MGR, ref.job_id)
        self.assertEqual(self.w.vrepo.jobs[ref.job_id]["technical_detail"], "")
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])

    def test_doctype_field_is_read_only_support_only(self):
        path = Path(__file__).resolve().parents[1] / "reckon_sales_agent" / "reckon_sales_agent" / "doctype" / \
            "video_generation_job" / "video_generation_job.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        field = next(f for f in doc["fields"] if f["fieldname"] == "technical_detail")
        self.assertEqual((field["read_only"], field["permlevel"]), (1, 1))
        self.assertIn("technical_detail", doc["field_order"])
        for perm in doc["permissions"]:
            if perm.get("permlevel") == 1:
                self.assertIn(perm["role"], {"System Manager", "Reckon Vendor Superuser"})


if __name__ == "__main__":
    unittest.main()
