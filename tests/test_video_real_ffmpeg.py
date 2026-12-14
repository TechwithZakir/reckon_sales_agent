"""Real FFmpeg integration (design 7.4, 15.4). Skipped when no ffmpeg binary is available.

Finds ffmpeg from ``RSA_TEST_FFMPEG`` (and ``RSA_TEST_FFPROBE``), then ``PATH``, then the ``imageio-ffmpeg`` wheel. Uses only
FFmpeg's own generated test sources (lavfi): no downloads, no network, no real providers. On the sandbox server:

    cd ~/frappe-bench/apps/reckon_sales_agent && RSA_TEST_FFMPEG=/usr/bin/ffmpeg RSA_TEST_FFPROBE=/usr/bin/ffprobe \
        /path/to/venv/bin/python -m unittest discover -s tests -p "test_video_real_ffmpeg.py" -v

Tests that need ``ffprobe`` skip on their own when it is missing (the imageio-ffmpeg wheel ships only ffmpeg).
"""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from reckon_sales_agent.media.video import ffmpeg as ff
from reckon_sales_agent.media.video.ffmpeg import (
    Assembler,
    AssemblyPlan,
    FFmpegConfig,
    LogoSpec,
    MemoryRenderLock,
    OverlaySpec,
    SubprocessRunner,
)
from reckon_sales_agent.media.video.quality import Expected, check_video


def _find(env: str, name: str) -> str:
    candidates = [os.environ.get(env, ""), shutil.which(name) or ""]
    if name == "ffmpeg":
        try:
            import imageio_ffmpeg

            candidates.append(imageio_ffmpeg.get_ffmpeg_exe())
        except Exception:  # noqa: BLE001
            pass
    return next((str(Path(c)) for c in candidates if c and Path(c).is_file()), "")


FFMPEG, FFPROBE = _find("RSA_TEST_FFMPEG", "ffmpeg"), _find("RSA_TEST_FFPROBE", "ffprobe")
W, H = 360, 640


def inspect(path: Path) -> dict:
    """Facts from ``ffmpeg -i`` (so the tests need no ffprobe)."""
    text = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr
    duration = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", text)
    video = re.search(r"Video: (\w+).*?, (yuv\w+)[^,]*, (\d+)x(\d+).*?, (\d+(?:\.\d+)?) fps", text)
    audio = re.search(r"Audio: (\w+).*?, (\d+) Hz", text)
    return {"seconds": int(duration[1]) * 3600 + int(duration[2]) * 60 + float(duration[3]) if duration else 0.0,
            "vcodec": video[1] if video else "", "pix": video[2] if video else "",
            "size": (int(video[3]), int(video[4])) if video else (0, 0), "fps": float(video[5]) if video else 0.0,
            "acodec": audio[1] if audio else "", "rate": int(audio[2]) if audio else 0,
            "subtitle_track": "Subtitle:" in text, "text": text}


def run(args: list[str], cwd: Path):
    done = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-800:]
    return done


@unittest.skipUnless(FFMPEG, "no ffmpeg binary available")
class RealFfmpegTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.cfg = FFmpegConfig(FFMPEG, FFPROBE or FFMPEG, timeout_seconds=120)
        self.asm = Assembler(self.cfg, SubprocessRunner(nice=0), MemoryRenderLock(), self.dir)
        run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x64",
             "-frames:v", "1", "logo.png"], self.dir)
        (self.dir / "overlay-01.txt").write_text("Spring sale\nstarts Friday", encoding="utf-8")
        (self.dir / "subs.srt").write_text("1\n00:00:00,500 --> 00:00:02,000\nSpring sale\n\n"
                                           "2\n00:00:02,200 --> 00:00:03,800\nVisit our shop\n", encoding="utf-8")

    def clip(self, name: str, seconds: float = 2.0):
        run(ff.build_test_clip_args(self.cfg, name, W, H, seconds), self.dir)

    def voice(self, name: str = "voice.wav"):
        """A quiet tone with 0.8 s of silence before and 1 s after (what text-to-speech often returns)."""
        run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
             "-af", "volume=0.05,adelay=800|800,apad=pad_dur=1", name], self.dir)

    def test_every_input_carries_the_protocol_whitelist(self):
        self.clip("a.mp4")
        self.voice()
        plans = [ff.build_normalize_args(self.cfg, "a.mp4", "n.mp4", W, H, 2), ff.build_audio_mix_args(
            self.cfg, "a.mp4", "voice.wav", "m.mp4", 2), ff.build_burn_subtitles_args(self.cfg, "a.mp4", "subs.srt", "b.mp4"),
            ff.build_soft_subtitles_args(self.cfg, "a.mp4", "subs.srt", "s.mp4"), ff.build_probe_args(self.cfg, "a.mp4"),
            ff.build_volumedetect_args(self.cfg, "a.mp4"), ff.build_voice_clean_args(self.cfg, "voice.wav", "c.wav"),
            ff.build_resize_args(self.cfg, "a.mp4", "r.mp4", 360, 450, "pad"),
            ff.build_overlay_args(self.cfg, "a.mp4", "o.mp4", W, H, [OverlaySpec("overlay-01.txt", "bottom", 0.2, 1.5)],
                                  LogoSpec("logo.png", "top_right")), ff.build_concat_args(self.cfg, "x.txt", "j.mp4")]
        for args in plans:
            for index, token in enumerate(args):
                if token == "-i":
                    self.assertEqual(args[index - 2:index], ["-protocol_whitelist", "file"], args)

    def test_network_inputs_are_refused_by_ffmpeg_itself(self):
        # a playlist that points at a network address, named like a video: with the whitelist FFmpeg must not connect
        (self.dir / "evil.mp4").write_text("#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:9/seg.ts\n#EXT-X-ENDLIST\n")
        args = [FFMPEG, "-hide_banner", "-nostdin", "-y", *ff._in("evil.mp4"), "-f", "null", "-"]
        done = subprocess.run(args, cwd=self.dir, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("refused", done.stderr.lower())            # never got as far as connecting
        self.assertNotIn("Connection to", done.stderr)

    def test_normalize_gives_common_size_rate_and_pixel_format(self):
        self.clip("a.mp4", 1.5)
        run(ff.build_normalize_args(self.cfg, "a.mp4", "n.mp4", W, H, 1.0), self.dir)
        facts = inspect(self.dir / "n.mp4")
        self.assertEqual((facts["size"], facts["fps"], facts["pix"], facts["vcodec"]), ((W, H), 30.0, "yuv420p", "h264"))
        self.assertEqual(facts["acodec"], "")                       # scene clips are silent
        self.assertAlmostEqual(facts["seconds"], 1.0, delta=0.15)

    def test_voice_clean_trims_silence_and_normalises_loudness(self):
        self.voice()
        before = inspect(self.dir / "voice.wav")["seconds"]
        self.asm.clean_voice("voice.wav", "job-1")
        after = inspect(self.dir / "voice-clean.wav")
        self.assertGreater(before, 3.5)
        self.assertTrue(1.4 < after["seconds"] < 2.7, after["seconds"])
        self.assertEqual(after["rate"], 44100)
        level = subprocess.run(ff.build_volumedetect_args(self.cfg, "voice-clean.wav"), cwd=self.dir,
                               capture_output=True, text=True).stderr
        mean, peak = ff.parse_volumedetect(level)
        self.assertTrue(-26 < mean < -8, mean)                      # about -16 LUFS from a -26 dB source
        self.assertLess(peak, -0.9)

    def test_full_assembly_with_logo_text_voice_and_subtitles(self):
        for name in ("s1.mp4", "s2.mp4"):
            self.clip(name, 2.0)
        self.voice()
        voice = self.asm.clean_voice("voice.wav", "job-1")
        plan = AssemblyPlan(clips=[("s1.mp4", 2.0), ("s2.mp4", 2.0)], width=W, height=H, output="final.mp4", audio=voice,
                            subtitles="subs.srt", overlays=[OverlaySpec("overlay-01.txt", "bottom", 0.2, 3.5)],
                            logo=LogoSpec("logo.png", "top_right"))
        self.assertEqual(self.asm.assemble(plan, "job-1"), "final.mp4")
        facts = inspect(self.dir / "final.mp4")
        self.assertEqual((facts["size"], facts["vcodec"], facts["pix"], facts["acodec"]), ((W, H), "h264", "yuv420p", "aac"))
        self.assertAlmostEqual(facts["seconds"], 4.0, delta=0.25)
        self.assertEqual(sorted(p.name for p in self.dir.glob("*.mp4") if p.name.startswith(("norm", "joined", "mixed",
                                                                                             "overlaid", "subbed"))), [])
        if not self.asm.can_burn_subtitles():                         # no libass: the soft track is the fallback
            self.assertTrue(facts["subtitle_track"])

    def test_soft_subtitle_fallback_works_without_a_renderer(self):
        self.clip("a.mp4", 3.0)
        run(ff.build_soft_subtitles_args(self.cfg, "a.mp4", "subs.srt", "soft.mp4"), self.dir)
        self.assertTrue(inspect(self.dir / "soft.mp4")["subtitle_track"])

    def test_burned_subtitles_when_the_build_has_them(self):
        if not self.asm.can_burn_subtitles():
            self.skipTest("this FFmpeg build has no subtitles filter")
        self.clip("a.mp4", 3.0)
        run(ff.build_burn_subtitles_args(self.cfg, "a.mp4", "subs.srt", "burned.mp4"), self.dir)
        facts = inspect(self.dir / "burned.mp4")
        self.assertEqual(facts["size"], (W, H))
        self.assertFalse(facts["subtitle_track"])                   # burned into the picture, not a track

    def test_resize_pad_and_crop_to_platform_shapes(self):
        self.clip("a.mp4", 1.5)
        for mode, size in (("pad", (360, 450)), ("crop", (360, 360)), ("pad", (640, 360))):
            name = f"r-{mode}-{size[0]}x{size[1]}.mp4"
            self.asm.resize("a.mp4", name, size[0], size[1], mode, "job-r")
            facts = inspect(self.dir / name)
            self.assertEqual((facts["size"], facts["pix"], facts["acodec"]), (size, "yuv420p", "aac"))   # sound is kept

    def test_oversized_output_is_stopped(self):
        self.clip("a.mp4", 1.0)
        tiny = FFmpegConfig(FFMPEG, FFMPEG, max_output_bytes=2048)
        asm = Assembler(tiny, SubprocessRunner(nice=0), MemoryRenderLock(), self.dir)
        with self.assertRaises(Exception) as ctx:
            asm.resize("a.mp4", "big.mp4", 360, 450, "pad", "job-big")
        self.assertIn(getattr(ctx.exception, "code", ""), ("render_too_large", "render_failed"))
        self.assertFalse((self.dir / "big.mp4").exists())

    @unittest.skipUnless(FFPROBE, "no ffprobe binary available")
    def test_probe_and_quality_checks_on_real_output(self):
        for name in ("s1.mp4", "s2.mp4"):
            self.clip(name, 2.0)
        self.voice()
        voice = self.asm.clean_voice("voice.wav", "job-1")
        self.asm.assemble(AssemblyPlan(clips=[("s1.mp4", 2.0), ("s2.mp4", 2.0)], width=W, height=H, output="final.mp4",
                                       audio=voice), "job-1")
        probe = self.asm.probe("final.mp4")
        self.assertEqual((probe.video_codec, probe.audio_codec, probe.pix_fmt), ("h264", "aac", "yuv420p"))
        report = check_video(probe, Expected(seconds=4.0, aspect_ratio="9:16", scene_count=2, scenes_done=2,
                                             with_voiceover=True), self.asm.loudness("final.mp4"))
        self.assertTrue(report.passed, report.notes())
        self.assertLess(abs(probe.audio_duration - probe.video_duration), 0.35)


if __name__ == "__main__":
    unittest.main()
