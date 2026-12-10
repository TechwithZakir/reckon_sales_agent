import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

from reckon_sales_agent.contracts.errors import ProviderUnavailable, Timeout, ValidationFailed
from reckon_sales_agent.media.video import ffmpeg as ff
from reckon_sales_agent.media.video.fake_runner import FakeRunner
from reckon_sales_agent.providers.tts_fake import make_wav
from reckon_sales_agent.providers.video_fake import make_fake_clip

CFG = ff.FFmpegConfig("/usr/bin/ffmpeg", "/usr/bin/ffprobe")
EVIL = ["a'b.mp4", 'a"b.mp4', "a\nb.mp4", "../a.mp4", "-a.mp4", "a;b.mp4", "a b;rm -rf.mp4", "a|b.mp4", "a$(x).mp4",
        "concat:a.mp4", "/etc/passwd", "C:\\x.mp4", "a`b`.mp4", "a.mp4\x00", "..", "", ".mp4", "a,b.mp4", "file:a.mp4",
        "a=b.mp4", "a\\b.mp4", "a%20b.mp4", "a&b.mp4", "a\rb.mp4"]


class ArgumentTests(unittest.TestCase):
    def all_builders(self, name):
        return [lambda: ff.build_normalize_args(CFG, name, "o.mp4", 720, 1280, 5),
                lambda: ff.build_normalize_args(CFG, "a.mp4", name, 720, 1280, 5),
                lambda: ff.build_concat_args(CFG, name, "o.mp4"),
                lambda: ff.build_audio_mix_args(CFG, name, "a.wav", "o.mp4"),
                lambda: ff.build_audio_mix_args(CFG, "v.mp4", name, "o.mp4"),
                lambda: ff.build_burn_subtitles_args(CFG, "v.mp4", name, "o.mp4"),
                lambda: ff.build_soft_subtitles_args(CFG, "v.mp4", name, "o.mp4"),
                lambda: ff.build_probe_args(CFG, name), lambda: ff.build_volumedetect_args(CFG, name),
                lambda: ff.build_concat_list([name])]

    def test_injection_strings_never_reach_arguments(self):
        for evil in EVIL:
            for build in self.all_builders(evil):
                with self.assertRaises(ValidationFailed, msg=repr(evil)):
                    build()

    def test_numbers_validated(self):
        for bad in (float("nan"), float("inf"), -1, 0, 1000, True, "5", None, "5; rm"):
            with self.assertRaises(ValidationFailed, msg=repr(bad)):
                ff.build_normalize_args(CFG, "a.mp4", "o.mp4", 720, 1280, bad)
        for bad in (0, 99999, "720", 7.5, True):
            with self.assertRaises(ValidationFailed, msg=repr(bad)):
                ff.build_normalize_args(CFG, "a.mp4", "o.mp4", bad, 1280, 5)

    def test_every_argument_is_a_plain_string_and_names_are_bare(self):
        args = ff.build_burn_subtitles_args(CFG, "joined.mp4", "subs.srt", "out.mp4")
        self.assertTrue(all(isinstance(a, str) for a in args))
        self.assertEqual(args[0], "/usr/bin/ffmpeg")
        self.assertIn("subtitles=filename=subs.srt:force_style='" + ff.SUBTITLE_STYLE + "'", args)
        for a in args:
            self.assertNotIn("\n", a)

    def test_subtitle_text_is_only_in_a_file_never_an_argument(self):
        # there is no builder parameter that accepts text: the signature takes a file name only
        import inspect
        for fn in (ff.build_burn_subtitles_args, ff.build_soft_subtitles_args):
            self.assertEqual(list(inspect.signature(fn).parameters), ["cfg", "video", "srt", "dst"])

    def test_size_cap_and_single_thread_flags(self):
        args = ff.build_normalize_args(CFG, "a.mp4", "o.mp4", 720, 1280, 5)
        self.assertEqual(args[args.index("-fs") + 1], str(CFG.max_output_bytes))
        self.assertEqual(args[args.index("-threads") + 1], "1")
        self.assertEqual(args[-1], "o.mp4")
        self.assertIn("-nostdin", args)

    def test_concat_uses_whitelist_and_list_file(self):
        args = ff.build_concat_args(CFG, "concat.txt", "o.mp4")
        self.assertEqual(args[args.index("-protocol_whitelist") + 1], "file")
        self.assertEqual(ff.build_concat_list(["a.mp4", "b.mp4"]), "file 'a.mp4'\nfile 'b.mp4'\n")
        with self.assertRaises(ValidationFailed):
            ff.build_concat_list([])

    def test_binary_resolution_needs_absolute_existing_path(self):
        with self.assertRaises(ProviderUnavailable) as ctx:
            ff.resolve_binary("ffmpeg", "ffmpeg")                       # relative: refused
        self.assertEqual(ctx.exception.code, "ffmpeg_missing")
        with self.assertRaises(ProviderUnavailable):
            ff.resolve_binary("/no/such/ffmpeg", "ffmpeg")
        self.assertEqual(ff.resolve_binary(sys.executable, "ffmpeg"), sys.executable)


class ProbeTests(unittest.TestCase):
    PROBE = json.dumps({"streams": [{"codec_type": "video", "codec_name": "h264", "width": 720, "height": 1280,
                                     "r_frame_rate": "30000/1001"}, {"codec_type": "audio", "codec_name": "aac"}],
                        "format": {"duration": "14.98", "size": "123456"}})

    def test_parse_probe(self):
        info = ff.parse_probe(self.PROBE)
        self.assertEqual((info.width, info.height, info.has_audio, info.has_video, info.size), (720, 1280, True, True, 123456))
        self.assertAlmostEqual(info.duration, 14.98)
        self.assertAlmostEqual(info.fps, 29.97, places=2)

    def test_audio_only_and_bad_json(self):
        info = ff.parse_probe(json.dumps({"streams": [{"codec_type": "audio"}], "format": {"duration": "2"}}))
        self.assertFalse(info.has_video)
        for bad in ("", "not json", "[]", '{"streams": 5}'):
            with self.assertRaises(ValidationFailed):
                ff.parse_probe(bad)

    def test_volumedetect(self):
        text = "x\n[Parsed_volumedetect_0 @ 0x1] mean_volume: -21.3 dB\n[Parsed_volumedetect_0 @ 0x1] max_volume: -3.0 dB\n"
        self.assertEqual(ff.parse_volumedetect(text), (-21.3, -3.0))
        self.assertIsNone(ff.parse_volumedetect("nothing"))
        self.assertEqual(ff.parse_volumedetect("mean_volume: -inf dB max_volume: -inf dB"), (-120.0, -120.0))


class RealProcessTests(unittest.TestCase):
    def test_timeout_kills_process_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "alive.txt"
            code = ("import time,sys,pathlib\n"
                    "time.sleep(1.5)\n"
                    f"pathlib.Path(r'{marker}').write_text('still running')\n")
            started = time.time()
            result = ff.SubprocessRunner(nice=0).run([sys.executable, "-c", code], tmp, 0.5)
            self.assertTrue(result.timed_out)
            self.assertLess(time.time() - started, 5)
            time.sleep(2.2)
            self.assertFalse(marker.exists())                         # the killed process never got to write

    def test_normal_run_and_no_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = ff.SubprocessRunner(nice=0).run([sys.executable, "-c", "print('a;b && c')"], tmp, 20)
            self.assertEqual((result.returncode, result.stdout.strip()), (0, "a;b && c"))
            bad = ff.SubprocessRunner(nice=0).run([sys.executable, "-c", "import sys; sys.exit(3)"], tmp, 20)
            self.assertEqual(bad.returncode, 3)

    def test_environment_is_scrubbed(self):
        import os
        os.environ["RSA_TEST_SECRET"] = "hunter2"
        self.addCleanup(os.environ.pop, "RSA_TEST_SECRET", None)
        with tempfile.TemporaryDirectory() as tmp:
            result = ff.SubprocessRunner(nice=0).run(
                [sys.executable, "-c", "import os; print(os.environ.get('RSA_TEST_SECRET'))"], tmp, 20)
            self.assertEqual(result.stdout.strip(), "None")

    def test_rejects_non_list_arguments(self):
        with self.assertRaises(ValidationFailed):
            ff.SubprocessRunner().run("ffmpeg -i x", ".", 5)           # a string would invite shell parsing


class LockTests(unittest.TestCase):
    def test_one_owner_at_a_time_and_expiry(self):
        clock = [100.0]
        lock = ff.MemoryRenderLock(lambda: clock[0])
        self.assertTrue(lock.acquire("a", 60))
        self.assertFalse(lock.acquire("b", 60))
        lock.release("b")                                              # not the owner: no effect
        self.assertFalse(lock.acquire("b", 60))
        clock[0] += 61
        self.assertTrue(lock.acquire("b", 60))                         # expired by itself
        lock.release("b")
        self.assertTrue(lock.acquire("c", 60))


def make_dir_with_clips(seconds=(3, 4), audio=None):
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    for i, sec in enumerate(seconds, 1):
        (root / f"scene-{i:02d}.mp4").write_bytes(make_fake_clip(sec, 1280, 720, f"s{i}"))
    if audio:
        (root / "voice.wav").write_bytes(make_wav(audio, "Hello there. Buy now."))
    return tmp, root


class AssemblerTests(unittest.TestCase):
    def setUp(self):
        ff._FILTER_CACHE.clear()

    def assembler(self, root, runner=None, cfg=CFG, lock=None):
        return ff.Assembler(cfg, runner or FakeRunner(), lock or ff.MemoryRenderLock(), root)

    def plan(self, **kw):
        base = {"clips": [("scene-01.mp4", 3.0), ("scene-02.mp4", 4.0)], "width": 720, "height": 1280,
                "output": "video-final.mp4"}
        base.update(kw)
        return ff.AssemblyPlan(**base)

    def test_full_pipeline_with_audio_and_subtitles_removes_intermediates(self):
        tmp, root = make_dir_with_clips(audio=7)
        self.addCleanup(tmp.cleanup)
        (root / "subs.srt").write_text("1\n00:00:00,000 --> 00:00:02,000\nHi\n")
        runner = FakeRunner()
        out = self.assembler(root, runner).assemble(self.plan(audio="voice.wav", subtitles="subs.srt"), "job1")
        self.assertEqual(out, "video-final.mp4")
        info = ff.parse_probe(runner.run([ "/fake/ffprobe", "-i", out], str(root), 5).stdout)
        self.assertEqual((info.width, info.height, info.has_audio, info.has_video), (720, 1280, True, True))
        self.assertAlmostEqual(info.duration, 7.0, places=1)
        left = sorted(p.name for p in root.iterdir())
        self.assertEqual(left, ["scene-01.mp4", "scene-02.mp4", "subs.srt", "video-final.mp4", "voice.wav"])
        steps = [c[-1] for c in runner.calls[:-1]]
        self.assertEqual(steps, ["norm-01.mp4", "norm-02.mp4", "joined.mp4", "mixed.mp4", "-filters", "subbed.mp4"])
        for call in runner.calls:                                       # fixed lists of bare names only
            self.assertTrue(all("/" not in a for a in call[1:] if a.endswith((".mp4", ".wav", ".srt", ".txt"))))

    def test_lock_released_after_success_and_failure(self):
        tmp, root = make_dir_with_clips()
        self.addCleanup(tmp.cleanup)
        lock = ff.MemoryRenderLock()
        self.assembler(root, FakeRunner(fail_on={"joined.mp4"}), lock=lock)
        with self.assertRaises(ProviderUnavailable):
            self.assembler(root, FakeRunner(fail_on={"joined.mp4"}), lock=lock).assemble(self.plan(), "j")
        self.assertTrue(lock.acquire("other", 10))                      # was released
        lock.release("other")
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["scene-01.mp4", "scene-02.mp4"])   # temp files removed

    def test_busy_lock_raises_render_busy_and_runs_nothing(self):
        tmp, root = make_dir_with_clips()
        self.addCleanup(tmp.cleanup)
        lock, runner = ff.MemoryRenderLock(), FakeRunner()
        lock.acquire("someone-else", 600)
        with self.assertRaises(ff.RenderBusy):
            self.assembler(root, runner, lock=lock).assemble(self.plan(), "j")
        self.assertEqual(runner.calls, [])

    def test_timeout_is_typed_and_cleans_up(self):
        tmp, root = make_dir_with_clips()
        self.addCleanup(tmp.cleanup)
        lock = ff.MemoryRenderLock()
        with self.assertRaises(Timeout) as ctx:
            self.assembler(root, FakeRunner(hang_on={"norm-02.mp4"}), lock=lock).assemble(self.plan(), "j")
        self.assertEqual(ctx.exception.code, "render_timeout")
        self.assertTrue(lock.acquire("next", 5))
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["scene-01.mp4", "scene-02.mp4"])

    def test_output_size_cap_enforced(self):
        tmp, root = make_dir_with_clips()
        self.addCleanup(tmp.cleanup)
        small = ff.FFmpegConfig("/f", "/p", max_output_bytes=1024)
        runner = FakeRunner(output_override={"joined.mp4": b"x" * 2048})
        with self.assertRaises(ValidationFailed) as ctx:
            self.assembler(root, runner, cfg=small).assemble(self.plan(), "j")
        self.assertEqual(ctx.exception.code, "render_too_large")
        self.assertFalse((root / "joined.mp4").exists())

    def test_empty_output_is_failure(self):
        tmp, root = make_dir_with_clips()
        self.addCleanup(tmp.cleanup)
        with self.assertRaises(ProviderUnavailable):
            self.assembler(root, FakeRunner(output_override={"joined.mp4": b""})).assemble(self.plan(), "j")

    def test_burn_failure_falls_back_to_soft_subtitles(self):
        tmp, root = make_dir_with_clips()
        self.addCleanup(tmp.cleanup)
        (root / "subs.srt").write_text("x")

        class NoLibass(FakeRunner):
            def run(self, args, cwd, timeout):
                if any(a.startswith("subtitles=") for a in args):
                    self.calls.append(list(args))
                    return ff.RunResult(1, "", "No such filter: subtitles")
                return super().run(args, cwd, timeout)
        runner = NoLibass()
        self.assembler(root, runner).assemble(self.plan(subtitles="subs.srt"), "j")
        self.assertTrue(any("mov_text" in c for c in runner.calls))

    def test_unsafe_output_or_clip_names_rejected_before_running(self):
        tmp, root = make_dir_with_clips()
        self.addCleanup(tmp.cleanup)
        runner = FakeRunner()
        for plan in (self.plan(output="../x.mp4"), self.plan(clips=[("a;b.mp4", 3.0)]), self.plan(audio="-bad.wav")):
            with self.assertRaises(ValidationFailed):
                self.assembler(root, runner).assemble(plan, "j")
        self.assertEqual(runner.calls, [])


if __name__ == "__main__":
    unittest.main()
