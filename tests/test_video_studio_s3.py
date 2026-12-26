"""Video and voice studio completeness (design 7.1, 7.4, 15.4): presets, options, overlays, logo, voice, resize, scene
revisions in Drive, render lock, FFmpeg argument safety and metrics. Pure or in-memory; no real provider is called."""

import base64
import io
import json
import struct
import unittest
import wave
import zlib
from unittest import mock

from test_video_service import BRIEF, MGR, USR, Base, req

from reckon_sales_agent.contracts.errors import (
    PermissionDenied,
    ProviderRejected,
    ProviderUnavailable,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.media.video import ffmpeg as ff
from reckon_sales_agent.media.video import options as vopt
from reckon_sales_agent.media.video import presets
from reckon_sales_agent.media.video.metrics import MemoryMetricsSource, build_snapshot
from reckon_sales_agent.media.video.quality import Expected, check_video
from reckon_sales_agent.providers import tts_google as g
from reckon_sales_agent.providers.tts_fake import FakeTTSProvider
from reckon_sales_agent.providers.tts_openai import OpenAITTSProvider
from reckon_sales_agent.providers.video_openai import OpenAIVideoProvider

CFG = ff.FFmpegConfig("/usr/bin/ffmpeg", "/usr/bin/ffprobe")


def _png(width: int, height: int) -> bytes:
    """A real tiny PNG made with the standard library, so the test is the same with or without Pillow."""
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    rows = (b"\x00" + b"\x10\x20\x30" * width) * height
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


PNG = _png(64, 32)
VIDEO_KEY = "fake/fake-video-1"


class PresetTests(unittest.TestCase):
    def test_only_the_four_design_durations(self):
        for seconds in (10, 15, 20, 30, 10.0):
            self.assertEqual(presets.check_duration(seconds), float(seconds))
        for seconds in (5, 12, 25, 60, 0, -1, "x", None, float("nan")):
            with self.assertRaises(ValidationFailed):
                presets.check_duration(seconds)

    def test_platforms(self):
        self.assertEqual(presets.platform("reels").aspect_ratio, "9:16")
        feed = presets.platform("instagram_feed")
        self.assertEqual((feed.width, feed.height), (720, 900))
        self.assertEqual({p.aspect_ratio for p in presets.PLATFORMS.values()}, {"9:16", "1:1", "4:5", "16:9"})
        with self.assertRaises(ValidationFailed):
            presets.platform("myspace")


class OptionTests(unittest.TestCase):
    def test_valid_options_round_trip(self):
        raw = {"voice": "en-US-Standard-C", "lexicon": {"Reckon": "reckon"}, "logo_position": "bottom_left",
               "platform": "reels", "overlays": [{"text": "  Save   20% today ", "position": "top", "scene": 1}]}
        opts = vopt.parse_options(raw)
        self.assertEqual(opts.overlays[0].text, "Save 20% today")
        self.assertEqual(vopt.VideoOptions.from_json(opts.to_json()), opts)

    def test_bad_options_are_refused_plainly(self):
        many = {str(i): "x" for i in range(60)}
        bad = [{"voice": "a b;rm"}, {"voice": "../x"}, {"logo_position": "middle"}, {"platform": "x"},
               {"overlays": [{"text": "x" * 81}]}, {"overlays": [{"text": "ok", "position": "left"}]},
               {"overlays": [{"text": "bad\x00char"}]}, {"overlays": [{"text": ""}]},
               {"overlays": [{"text": "ok"}] * 7}, {"overlays": [{"text": "ok", "scene": 0}]},
               {"overlays": [{"text": "ok", "scene": True}]}, {"lexicon": many},
               {"lexicon": {"x" * 41: "y"}}, {"lexicon": {"a": 5}}, {"lexicon": ["a"]}, "text"]
        for raw in bad:
            with self.assertRaises(ValidationFailed, msg=str(raw)):
                vopt.parse_options(raw)

    def test_lexicon_replaces_whole_words_only(self):
        lex = {"Reckon": "wreck-on", "ERP": "E R P"}
        self.assertEqual(vopt.apply_lexicon("Reckon and reckoning use ERP.", lex), "wreck-on and reckoning use E R P.")
        self.assertEqual(vopt.apply_lexicon("আমাদের রেকন", {"রেকন": "রেকন"}), "আমাদের রেকন")

    def test_wrap_keeps_text_inside_four_short_lines(self):
        out = vopt.wrap_text("Spring sale starts Friday at nine in the morning at every shop " * 3)
        self.assertLessEqual(len(out.splitlines()), 4)
        self.assertTrue(all(len(line) <= 22 for line in out.splitlines()))
        self.assertTrue(all(len(line) <= 22 for line in vopt.wrap_text("x" * 100).splitlines()))


class FfmpegSafetyTests(unittest.TestCase):
    OVER = [ff.OverlaySpec("overlay-01.txt", "bottom", 0.2, 3.0)]

    def test_overlay_graph_is_fixed_and_text_is_only_in_a_file(self):
        args = ff.build_overlay_args(CFG, "joined.mp4", "overlaid.mp4", 720, 1280, self.OVER,
                                     ff.LogoSpec("logo.png", "top_right"))
        graph = args[args.index("-filter_complex") + 1]
        self.assertIn("textfile=overlay-01.txt", graph)
        self.assertIn("overlay=x=main_w-overlay_w-", graph)
        self.assertEqual(args[args.index("-map") + 1], "[tx]")
        self.assertTrue(all(isinstance(a, str) for a in args))

    def test_text_sits_inside_the_safe_area(self):
        self.assertLess(int(ff.text_y("bottom", 720, 1280)), int(0.75 * 1280))     # above the platform's own buttons
        self.assertEqual(ff.logo_margins(720, 1280, "bottom_right"), (36, 128))    # 5% side, 10% bottom of a tall picture
        self.assertEqual(ff.logo_margins(720, 1280, "top_left"), (36, 36))
        self.assertEqual(ff.logo_margins(1280, 720, "bottom_left"), (36, 36))

    def test_every_variable_is_validated(self):
        def over(*overlays, logo=None):
            return ff.build_overlay_args(CFG, "a.mp4", "o.mp4", 720, 1280, list(overlays), logo)

        with self.assertRaises(ValidationFailed):
            over(logo=ff.LogoSpec("logo.png", "middle"))
        with self.assertRaises(ValidationFailed):
            over(ff.OverlaySpec("t.txt", "left", 0, 1))
        with self.assertRaises(ValidationFailed):
            over(ff.OverlaySpec("t.txt", "top", 0, float("nan")))
        with self.assertRaises(ValidationFailed):
            over()                                                                  # nothing to draw
        with self.assertRaises(ValidationFailed):
            over(logo=ff.LogoSpec("logo.png", "top_left", 90))
        with self.assertRaises(ValidationFailed):
            ff.build_resize_args(CFG, "a.mp4", "r.mp4", 720, 900, "stretch")

    def test_font_files_come_only_from_a_safe_absolute_path(self):
        good = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        cfg = ff.FFmpegConfig("/usr/bin/ffmpeg", "/usr/bin/ffprobe", font_file=good)
        args = ff.build_overlay_args(cfg, "a.mp4", "o.mp4", 720, 1280, self.OVER, None)
        self.assertIn(f"fontfile={good}", args[args.index("-filter_complex") + 1])
        for bad in ("relative.ttf", "/x/../etc/passwd.ttf", "/fonts/a:b.ttf", "/fonts/a b.ttf", "/fonts/a';x.ttf",
                    "/fonts/a.txt"):
            cfg = ff.FFmpegConfig("/usr/bin/ffmpeg", "/usr/bin/ffprobe", font_file=bad)
            with self.assertRaises(ValidationFailed, msg=bad):
                ff.build_overlay_args(cfg, "a.mp4", "o.mp4", 720, 1280, self.OVER, None)

    def test_path_traversal_and_option_injection_names_are_refused(self):
        hostile = ["../a.mp4", "..\\a.mp4", "/etc/passwd", "-i.mp4", "a b;c.mp4", "a:b.mp4", "a.mp4 ", "x/y.mp4",
                   "http://x/y.mp4", "a'b.mp4", "a\nb.mp4", "a" * 120 + ".mp4"]
        for name in hostile:
            for build in self.hostile_builds(name, name[:-4]):
                with self.assertRaises(ValidationFailed, msg=name):
                    build()

    def hostile_builds(self, name, stem):
        return [
            lambda: ff.build_resize_args(CFG, name, "o.mp4", 720, 900, "pad"),
            lambda: ff.build_resize_args(CFG, "a.mp4", name, 720, 900, "pad"),
            lambda: ff.build_voice_clean_args(CFG, stem + ".wav", "c.wav"),
            lambda: ff.build_overlay_args(CFG, name, "o.mp4", 720, 1280, self.OVER, None),
            lambda: ff.build_overlay_args(CFG, "a.mp4", "o.mp4", 720, 1280, [ff.OverlaySpec(stem + ".txt", "top", 0, 1)],
                                          None),
            lambda: ff.build_overlay_args(CFG, "a.mp4", "o.mp4", 720, 1280, [], ff.LogoSpec(stem + ".png", "top_left")),
        ]

    def test_assembler_refuses_hostile_overlay_and_logo_names_before_running_anything(self):
        runner = mock.Mock()
        asm = ff.Assembler(CFG, runner, ff.MemoryRenderLock(), ".")
        for plan_kw in ({"overlays": [ff.OverlaySpec("../t.txt", "top", 0, 1)]},
                        {"logo": ff.LogoSpec("../l.png", "top_left")}):
            with self.assertRaises(ValidationFailed):
                asm.assemble(ff.AssemblyPlan(clips=[("a.mp4", 2)], width=720, height=1280, output="o.mp4", **plan_kw), "j")
        runner.run.assert_not_called()

    def test_voice_clean_trims_both_ends_and_normalises(self):
        args = ff.build_voice_clean_args(CFG, "voice.mp3", "voice-clean.wav")
        af = args[args.index("-af") + 1]
        self.assertEqual(af.count("silenceremove"), 2)
        self.assertEqual(af.count("areverse"), 2)
        self.assertTrue(af.endswith(ff.LOUDNORM))
        self.assertEqual(args[-1], "voice-clean.wav")

    def test_every_file_input_has_the_protocol_whitelist(self):
        built = [ff.build_normalize_args(CFG, "a.mp4", "n.mp4", 360, 640, 2), ff.build_concat_args(CFG, "x.txt", "j.mp4"),
                 ff.build_audio_mix_args(CFG, "a.mp4", "v.wav", "m.mp4", 2),
                 ff.build_burn_subtitles_args(CFG, "a.mp4", "s.srt", "b.mp4"),
                 ff.build_soft_subtitles_args(CFG, "a.mp4", "s.srt", "s.mp4"), ff.build_probe_args(CFG, "a.mp4"),
                 ff.build_volumedetect_args(CFG, "a.mp4"), ff.build_voice_clean_args(CFG, "v.wav", "c.wav"),
                 ff.build_resize_args(CFG, "a.mp4", "r.mp4", 360, 450, "crop"),
                 ff.build_overlay_args(CFG, "a.mp4", "o.mp4", 360, 640, self.OVER, ff.LogoSpec("l.png", "top_left"))]
        for args in built:
            inputs = [i for i, token in enumerate(args) if token == "-i"]
            self.assertTrue(inputs)
            for index in inputs:
                self.assertEqual(args[index - 2:index], ["-protocol_whitelist", "file"], args)


class ProbeAndQualityTests(unittest.TestCase):
    PROBE = {"streams": [
        {"codec_type": "video", "codec_name": "h264", "width": 720, "height": 1280, "r_frame_rate": "30/1",
         "pix_fmt": "yuv420p", "duration": "15.000"},
        {"codec_type": "audio", "codec_name": "aac", "sample_rate": "44100", "duration": "14.980"}],
        "format": {"duration": "15.000", "size": "900000"}}

    def info(self, **changes):
        data = json.loads(json.dumps(self.PROBE))
        for path, value in changes.items():
            stream, key = path.split("__")
            data["streams"][int(stream)][key] = value
        return ff.parse_probe(json.dumps(data))

    def exp(self, **kw):
        base = {"seconds": 15.0, "aspect_ratio": "9:16", "scene_count": 3, "scenes_done": 3, "with_voiceover": True}
        return Expected(**{**base, **kw})

    def test_probe_reads_codecs_pixel_format_and_stream_durations(self):
        info = self.info()
        self.assertEqual((info.video_codec, info.audio_codec, info.pix_fmt, info.sample_rate, info.fps),
                         ("h264", "aac", "yuv420p", 44100, 30.0))
        self.assertAlmostEqual(info.audio_duration, 14.98)

    def test_good_file_passes_and_reports_sync(self):
        report = check_video(self.info(), self.exp(), (-18.0, -3.0))
        self.assertTrue(report.passed)
        self.assertIn("in step", " ".join(c.message for c in report.checks))

    def test_drifting_sound_warns_then_fails(self):
        warn = check_video(self.info(**{"1__duration": "14.4"}), self.exp(), (-18.0, -3.0))
        self.assertTrue(warn.passed)
        self.assertIn("apart", " ".join(warn.notes()))
        self.assertFalse(check_video(self.info(**{"1__duration": "13.0"}), self.exp(), (-18.0, -3.0)).passed)

    def test_wrong_codec_fails(self):
        self.assertFalse(check_video(self.info(**{"0__codec_name": "vp9"}), self.exp(), (-18.0, -3.0)).passed)
        self.assertFalse(check_video(self.info(**{"1__codec_name": "opus"}), self.exp(), (-18.0, -3.0)).passed)

    def test_four_by_five_is_a_known_shape(self):
        info = self.info(**{"0__width": 720, "0__height": 900})
        self.assertTrue(check_video(info, self.exp(aspect_ratio="4:5"), (-18.0, -3.0)).passed)


class RenderLockTests(unittest.TestCase):
    def test_a_dead_workers_lock_expires_and_the_next_render_starts(self):
        clock = [1000.0]
        lock = ff.MemoryRenderLock(lambda: clock[0])
        self.assertTrue(lock.acquire("worker-1", 1500))
        self.assertFalse(lock.acquire("worker-2", 1500))            # one render at a time
        clock[0] += 1499
        self.assertFalse(lock.acquire("worker-2", 1500))
        clock[0] += 2                                               # worker-1 died: its lock ran out
        self.assertTrue(lock.acquire("worker-2", 1500))
        lock.release("worker-1")                                    # a late release by the dead worker changes nothing
        self.assertFalse(lock.acquire("worker-3", 1500))

    def test_workdir_is_measured_for_the_temp_cap(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "big.bin").write_bytes(b"x" * 100)
            asm = ff.Assembler(ff.FFmpegConfig("/f", "/p", max_workdir_bytes=10), mock.Mock(), ff.MemoryRenderLock(), tmp)
            self.assertEqual(asm.workdir_bytes(), 100)


class GoogleTTSTests(unittest.TestCase):
    def wav(self, frames=800):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(b"\x01\x00" * frames)
        return buf.getvalue()

    def http(self, status=200, payload=None):
        calls = []

        def request(method, url, **kw):
            calls.append((method, url, kw))
            response = mock.Mock(status_code=status)
            response.json.return_value = payload
            return response

        return mock.Mock(request=request), calls

    def audio(self):
        return {"audioContent": base64.b64encode(self.wav()).decode()}

    def test_request_shape_and_key_in_header_only(self):
        http, calls = self.http(payload=self.audio())
        provider = g.GoogleTTSProvider("SECRETKEY", http=http)
        data, meta = provider.synthesize("Hello there.", "English")
        method, url, kw = calls[0]
        self.assertEqual((method, url), ("POST", "https://texttospeech.googleapis.com/v1/text:synthesize"))
        self.assertEqual(kw["json"], {"input": {"text": "Hello there."}, "voice": {"languageCode": "en-US"},
                                      "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000}})
        self.assertEqual(kw["headers"], {"X-Goog-Api-Key": "SECRETKEY"})
        self.assertNotIn("SECRETKEY", url)
        self.assertFalse(kw["allow_redirects"])
        self.assertEqual((data[:4], meta["format"], meta["locale"]), (b"RIFF", "wav", "en-US"))
        self.assertNotIn("SECRETKEY", repr(provider))

    def test_bangla_uses_bn_in_and_a_named_voice_must_match_the_language(self):
        http, calls = self.http(payload=self.audio())
        provider = g.GoogleTTSProvider("k", http=http)
        provider.synthesize("আমাদের দোকানে আসুন।", "Bangla", voice="bn-IN-Wavenet-A")
        self.assertEqual(calls[0][2]["json"]["voice"], {"languageCode": "bn-IN", "name": "bn-IN-Wavenet-A"})
        for voice in ("en-US-Standard-A", "bn-BD-Standard-A", "bn-IN-x; drop", "../x"):
            with self.assertRaises(ValidationFailed, msg=voice):
                provider.synthesize("আমাদের দোকান।", "Bangla", voice=voice)

    def test_long_text_is_cut_at_sentences_and_joined_into_one_wav(self):
        http, calls = self.http(payload=self.audio())
        text = " ".join(["আমাদের দোকানে সবকিছু পাওয়া যায়।"] * 150)
        parts = g.split_text(text)
        self.assertTrue(all(len(p.encode()) <= 4500 for p in parts) and len(parts) >= 2)
        short = text[:3900]
        data, _ = g.GoogleTTSProvider("k", http=http).synthesize(short, "Bangla")
        self.assertEqual(len(calls), len(g.split_text(short)))
        self.assertGreaterEqual(len(calls), 2)
        with wave.open(io.BytesIO(data)) as w:
            self.assertEqual(w.getnframes(), 800 * len(calls))

    def test_no_key_and_vendor_errors_are_plain(self):
        with self.assertRaises(ProviderRejected) as ctx:
            g.GoogleTTSProvider("").synthesize("Hello.", "English")
        self.assertEqual(ctx.exception.code, "provider_auth")
        self.assertIn("not set up", ctx.exception.message_for_user)
        for status, error in ((401, ProviderRejected), (403, ProviderRejected), (429, ProviderUnavailable),
                              (503, ProviderUnavailable), (400, ProviderRejected)):
            http, _ = self.http(status=status, payload={"error": {"message": "secret text SECRETKEY"}})
            with self.assertRaises(error) as ctx:
                g.GoogleTTSProvider("SECRETKEY", http=http).synthesize("Hello.", "English")
            self.assertNotIn("SECRETKEY", ctx.exception.message_for_user + ctx.exception.detail)
            self.assertNotIn("image", ctx.exception.message_for_user.lower())
            self.assertNotIn("picture", ctx.exception.message_for_user.lower())

    def test_network_failures_become_typed_errors_without_the_message(self):
        class ReadTimeout(Exception):
            pass

        http = mock.Mock(request=mock.Mock(side_effect=ReadTimeout("https://x/?key=SECRETKEY")))
        with self.assertRaises(Timeout) as ctx:
            g.GoogleTTSProvider("SECRETKEY", http=http).synthesize("Hello.", "English")
        self.assertNotIn("SECRETKEY", ctx.exception.message_for_user + ctx.exception.detail)

    def test_empty_or_broken_audio_is_refused(self):
        for payload in ({"audioContent": ""}, {}, {"audioContent": "!!notbase64"}):
            http, _ = self.http(payload=payload)
            with self.assertRaises(ProviderUnavailable):
                g.GoogleTTSProvider("k", http=http).synthesize("Hello.", "English")

    def test_voice_list_shape_and_filter(self):
        payload = {"voices": [
            {"languageCodes": ["bn-IN"], "name": "bn-IN-Standard-B", "ssmlGender": "MALE", "naturalSampleRateHertz": 24000},
            {"languageCodes": ["bn-IN"], "name": "bn-IN-Wavenet-A", "ssmlGender": "FEMALE", "naturalSampleRateHertz": 24000},
            {"languageCodes": ["bn-IN"], "name": "bn-IN-Standard-A", "ssmlGender": "FEMALE", "naturalSampleRateHertz": 24000},
            {"name": "bad name"}]}
        http, calls = self.http(payload=payload)
        voices = g.GoogleTTSProvider("k", http=http, voice_type="Standard").list_voices("Bangla")
        self.assertEqual([v["name"] for v in voices], ["bn-IN-Standard-A", "bn-IN-Standard-B"])
        self.assertEqual((calls[0][0], calls[0][2]["params"]), ("GET", {"languageCode": "bn-IN"}))
        self.assertEqual(g.GoogleTTSProvider("k", http=http).list_voices("French"), [])

    def test_price_and_estimate(self):
        self.assertEqual(g.GoogleTTSProvider("k", price_per_char=0.000004).estimate_cost(1000), 0.004)


class OpenAIAdapterTests(unittest.TestCase):
    def test_openai_tts_voice_list_and_choice(self):
        client = mock.Mock()
        client.audio.speech.create.return_value = mock.Mock(content=b"mp3bytes")
        provider = OpenAITTSProvider("k", client=client)
        self.assertIn("nova", provider.voices("English"))
        self.assertEqual(provider.voices("Bangla"), [])
        _data, meta = provider.synthesize("Hello there.", "English", voice="nova")
        self.assertEqual(client.audio.speech.create.call_args.kwargs["voice"], "nova")
        self.assertEqual(meta["voice"], "nova")
        with self.assertRaises(ValidationFailed):
            provider.synthesize("Hello there.", "English", voice="not-a-voice")

    def test_openai_video_follows_the_sdk_shape_and_polls(self):
        client = mock.Mock()
        states = iter([mock.Mock(id="v1", status="in_progress"), mock.Mock(id="v1", status="completed")])
        client.videos.create.return_value = mock.Mock(id="v1", status="queued")
        client.videos.retrieve.side_effect = lambda _id: next(states)
        client.videos.download_content.return_value = mock.Mock(content=b"mp4bytes")
        provider = OpenAIVideoProvider("k", client=client, sleep=lambda s: None, price_per_second=0.1)
        data, meta = provider.generate_scene("a shoe on a table", 5.0, "9:16", [])
        self.assertEqual((data, meta["seconds"]), (b"mp4bytes", 8))
        self.assertEqual(client.videos.create.call_args.kwargs,
                         {"prompt": "a shoe on a table", "model": "sora-2", "seconds": "8", "size": "720x1280"})
        self.assertEqual(provider.estimate_cost(5, "9:16", "standard"), 0.5)

    def test_openai_video_errors_are_typed_and_plain(self):
        provider = OpenAIVideoProvider("k", client=mock.Mock(), sleep=lambda s: None)
        with self.assertRaises(ValidationFailed):
            provider.generate_scene("x shoe", 5, "1:1", [])
        failed = mock.Mock()
        failed.videos.create.return_value = mock.Mock(id="v", status="failed")
        with self.assertRaises(ProviderRejected):
            OpenAIVideoProvider("k", client=failed).generate_scene("a shoe", 5, "9:16", [])
        gone = mock.Mock()
        gone.videos.create.side_effect = type("NotFoundError", (Exception,), {"status_code": 404})("sk-secret")
        with self.assertRaises(ProviderRejected) as ctx:
            OpenAIVideoProvider("k", client=gone).generate_scene("a shoe", 5, "9:16", [])
        self.assertNotIn("sk-secret", ctx.exception.message_for_user + ctx.exception.detail)
        with self.assertRaises(ProviderRejected) as ctx:
            OpenAIVideoProvider("").generate_scene("a shoe", 5, "9:16", [])
        self.assertEqual(ctx.exception.code, "provider_not_configured")

    def test_openai_video_times_out(self):
        client = mock.Mock()
        client.videos.create.return_value = mock.Mock(id="v", status="queued")
        client.videos.retrieve.return_value = mock.Mock(id="v", status="in_progress")
        ticks = iter(range(0, 10000, 100))
        provider = OpenAIVideoProvider("k", client=client, sleep=lambda s: None, now=lambda: next(ticks),
                                       max_wait_seconds=300)
        with self.assertRaises(Timeout):
            provider.generate_scene("a shoe", 5, "9:16", [])


class Spy:
    """Record every FFmpeg argument list while still running the fake runner."""

    def __init__(self, world):
        self.seen, orig = [], world.runner.run
        world.runner.run = lambda args, cwd, timeout: (self.seen.append(list(args)), orig(args, cwd, timeout))[1]

    def step(self, flag):
        return next(a for a in self.seen if flag in a)


class StudioServiceTests(Base):
    def storyboard(self, options, **kw):
        return self.svc.create_storyboard("acme", USR, req(**kw), options)

    def test_target_duration_must_be_a_design_preset(self):
        for seconds in (5, 12, 25, 60):
            with self.assertRaises(ValidationFailed):
                self.create(target_seconds=seconds)
        for seconds in (10, 15, 20, 30):
            self.assertEqual(self.create(target_seconds=seconds).status, "storyboard_review")

    def test_options_are_stored_validated_and_editable_until_approval(self):
        ref = self.storyboard({"overlays": [{"text": "Save today", "position": "top", "scene": 1}],
                               "voice": "fake-english-a", "lexicon": {"shoe": "shoo"}, "logo_position": "none",
                               "platform": "reels"})
        stored = vopt.VideoOptions.from_json(self.w.vrepo.jobs[ref.job_id]["options"])
        self.assertEqual((stored.platform, stored.voice, stored.logo_position), ("reels", "fake-english-a", "none"))
        with self.assertRaises(ValidationFailed):                    # a scene that does not exist
            self.svc.set_options("acme", USR, ref.job_id, {"overlays": [{"text": "x", "scene": 9}]})
        with self.assertRaises(ValidationFailed):                    # a wide platform for a tall video
            self.svc.set_options("acme", USR, ref.job_id, {"platform": "landscape"})
        self.svc.set_options("acme", USR, ref.job_id, {"overlays": [{"text": "New text"}]})
        self.approve(ref)
        with self.assertRaises(ValidationFailed):
            self.svc.set_options("acme", USR, ref.job_id, {})

    def test_options_cannot_use_a_banned_claim(self):
        self.w.repo.brands["acme"] = {"banned_claims": "guaranteed results"}
        with self.assertRaises(ValidationFailed):
            self.storyboard({"overlays": [{"text": "Guaranteed results"}]})

    def test_overlay_text_goes_to_files_and_the_render_gets_the_overlay_step(self):
        ref = self.storyboard({"overlays": [{"text": "Save 20% today", "position": "top", "scene": 1},
                                            {"text": "Visit us"}]})
        self.approve(ref)
        spy = Spy(self.w)
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        step = spy.step("-filter_complex")
        graph = step[step.index("-filter_complex") + 1]
        self.assertEqual(graph.count("drawtext"), 2)
        self.assertNotIn("Save 20%", " ".join(step))
        self.assertIn("between(t,0.200,", graph)

    def test_logo_is_read_from_the_companys_drive_and_checked(self):
        self.w.repo.brands["acme"] = {"logo_drive_file_id": "LOGOFILEID1234567890", "logo_required": 1}
        with mock.patch.object(self.w.storage, "open_stream", lambda company, file_id: iter([PNG])):
            ref = self.started()
            spy = Spy(self.w)
            self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        step = spy.step("-filter_complex")
        self.assertIn("logo.png", step)
        self.assertIn("overlay=x=main_w-overlay_w-", step[step.index("-filter_complex") + 1])

    def test_no_logo_step_when_the_person_chose_none(self):
        self.w.repo.brands["acme"] = {"logo_drive_file_id": "LOGOFILEID1234567890"}
        ref = self.storyboard({"logo_position": "none"})
        self.approve(ref)
        spy = Spy(self.w)
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        self.assertFalse(any("-filter_complex" in a for a in spy.seen))

    def graph(self, brand, options=None):
        self.w.repo.brands["acme"] = {"logo_drive_file_id": "LOGOFILEID1234567890", **brand}
        with mock.patch.object(self.w.storage, "open_stream", lambda company, file_id: iter([PNG])):
            ref = self.storyboard(options or {})
            self.approve(ref)
            spy = Spy(self.w)
            self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        step = spy.step("-filter_complex")
        return step[step.index("-filter_complex") + 1]

    def test_the_brand_place_and_margin_are_used(self):
        graph = self.graph({"logo_position": "top_left", "logo_scale_pct": 30, "logo_margin_pct": 10})
        self.assertIn("overlay=x=72:y=72:", graph)
        self.assertIn(":shortest=1[ov]", graph)

    def test_a_place_chosen_for_this_video_wins(self):
        graph = self.graph({"logo_position": "top_left"}, {"logo_position": "centre"})
        self.assertIn("overlay=x=(main_w-overlay_w)/2:y=(main_h-overlay_h)/2:", graph)

    def test_a_required_logo_cannot_be_left_off(self):
        self.w.repo.brands["acme"] = {"logo_drive_file_id": "LOGOFILEID1234567890", "logo_required": 1}
        with self.assertRaises(ValidationFailed):
            self.storyboard({"logo_position": "none"})
        self.assertTrue(self.svc.logo_rules("acme", USR)["logo_required"])

    def test_logo_setting_follows_the_brand(self):
        brand = {"logo_drive_file_id": "x", "logo_position": "bottom_left", "logo_scale_pct": 50, "logo_margin_pct": 0}
        self.assertEqual(vopt.logo_setting("", brand), vopt.LogoSetting("bottom_left", 40.0, 2.0))
        self.assertIsNone(vopt.logo_setting("none", brand))
        self.assertIsNotNone(vopt.logo_setting("none", {**brand, "logo_required": 1}))   # ticked after the plan
        self.assertIsNone(vopt.logo_setting("", {"logo_required": 1}))                   # no logo set yet

    def test_a_tall_logo_is_sized_as_on_a_picture(self):
        spec = ff.LogoSpec("logo.png", "top_left", 40, 5, (100, 1000))
        graph, _label = ff.build_overlay_filter(CFG, 1280, 720, [], spec)
        self.assertIn("scale=29:288[lg]", graph)

    def test_a_logo_that_is_not_a_picture_is_refused(self):
        self.w.repo.brands["acme"] = {"logo_drive_file_id": "LOGOFILEID1234567890"}
        with mock.patch.object(self.w.storage, "open_stream", lambda company, file_id: iter([b"MZ not a picture" * 3])):
            ref = self.started()
            self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        self.assertIn("PNG or JPEG", self.job(ref)["message"])
        self.assertEqual(self.job(ref)["cost_report"]["open"], 0)

    def tts_calls(self):
        return [c for p in self.w.vbook.made if isinstance(p, FakeTTSProvider) for c in p.calls]

    def test_voice_choice_reaches_the_voice_provider(self):
        ref = self.storyboard({"voice": "fake-english-b"}, brief=BRIEF)
        self.approve(ref)
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        self.assertEqual([c["voice"] for c in self.tts_calls()], ["fake-english-b"])

    def test_pronunciation_changes_the_voice_text_only(self):
        plain = self.started()
        self.run_all()
        base_chars = self.tts_calls()[0]["characters"]
        board = self.svc.get_storyboard("acme", USR, plain.job_id)
        word = next(w for s in board.scenes for w in s.narration.split() if len(w) > 3).strip(".,!?")
        ref = self.storyboard({"lexicon": {word: "ZZZ-SOUND-SPELLING"}})
        self.approve(ref)
        self.run_all()
        self.assertGreater(self.tts_calls()[1]["characters"], base_chars)

    def test_unknown_voice_is_a_plain_failure_not_a_charge(self):
        ref = self.storyboard({"voice": "no-such-voice"})
        self.approve(ref)
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        self.assertEqual(self.job(ref)["cost_report"]["open"], 0)


class SceneRevisionTests(Base):
    def scene_rows(self, ref):
        return {s["scene_no"]: s for s in self.w.vrepo.scenes(ref.job_id)}

    def test_each_finished_scene_is_saved_in_drive_with_its_metadata(self):
        ref = self.finished()
        for row in self.scene_rows(ref).values():
            self.assertTrue(row["drive_file_id"], row)
            self.assertEqual(row["stored"], 1)
            self.assertEqual(len(row["checksum_sha256"]), 64)
        left = self.w.workspaces.list_job_ids()
        self.assertEqual(left, [self.w.vrepo.jobs[ref.job_id]["processing_job"]])    # only the final video is waiting

    def test_resume_with_n_minus_one_scenes_stored_never_regenerates_paid_scenes(self):
        ref = self.started(target_seconds=15)                        # three scenes
        calls = {"n": 0}
        real = self.w.vsvc.provider_factory

        def factory(entry):
            provider = real(entry)
            if entry.capability.value == "video":
                generate = provider.generate_scene

                def counted(*a, **k):
                    calls["n"] += 1
                    if calls["n"] == 3:
                        raise ProviderRejected("refused", "policy")      # scene 3 fails once
                    return generate(*a, **k)

                provider.generate_scene = counted
            return provider

        self.w.vsvc.provider_factory = factory
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        rows = self.scene_rows(ref)
        self.assertEqual([rows[1]["stored"], rows[2]["stored"], rows[3]["status"]], [1, 1, "failed"])
        paid = calls["n"]
        self.w.workspaces.release(self.w.vrepo.jobs[ref.job_id]["processing_job"])   # scratch folder lost
        self.svc.retry_scene("acme", MGR, ref.job_id, 3)
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        self.assertEqual(calls["n"] - paid, 1)                       # only scene 3 was generated again
        self.assertEqual(self.job(ref)["status"], "needs_review")

    def test_a_crash_after_all_scenes_resumes_from_drive_without_paying_again(self):
        ref = self.started(target_seconds=10)
        self.w.runner.fail_on = {"joined.mp4"}                       # assembly fails after every scene was paid
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        paid = self.w.vbook.calls.count(VIDEO_KEY)
        self.w.workspaces.release(self.w.vrepo.jobs[ref.job_id]["processing_job"])
        self.w.runner.fail_on = set()
        self.svc.retry_job("acme", MGR, ref.job_id)
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        self.assertEqual(self.w.vbook.calls.count(VIDEO_KEY), paid)

    def test_a_scene_that_could_not_be_saved_never_loses_the_paid_clip(self):
        with mock.patch.object(self.w.storage, "upload", side_effect=ProviderUnavailable("drive down", "x")):
            ref = self.finished()
        self.assertFalse(any(r["stored"] for r in self.scene_rows(ref).values()))
        self.assertEqual(self.job(ref)["status"], "needs_review")
        self.assertEqual(self.w.vbook.calls.count(VIDEO_KEY), len(self.scene_rows(ref)))

    def test_a_scene_read_back_with_the_wrong_checksum_is_refused(self):
        ref = self.finished(target_seconds=10)
        proc = self.w.vrepo.jobs[ref.job_id]["processing_job"]
        row = self.scene_rows(ref)[1]
        self.w.vrepo.update_scene(row["name"], checksum_sha256="0" * 64)
        with self.assertRaises(ProviderUnavailable):
            self.svc._restore_scene("acme", proc, self.w.vrepo.scene_rows[row["name"]])
        self.assertFalse(self.w.workspaces.file_path(proc, row["clip_file"]).exists())


class ObservabilityFieldTests(Base):
    def test_failed_step_is_recorded(self):
        self.w.runner.fail_on = {"joined.mp4"}
        ref = self.started()
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        self.assertEqual(self.w.vrepo.jobs[ref.job_id]["failed_step"], "assembly")

    def test_waiting_for_the_render_slot_is_measured(self):
        ref = self.started()
        self.w.lock.acquire("another", 600)
        self.assertEqual(self.run_all(), [(ref.job_id, "waiting")])
        self.w.lock.release("another")
        self.w.now += 400
        self.svc.recover_stale()
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        self.assertGreaterEqual(self.w.vrepo.jobs[ref.job_id]["render_wait_seconds"], 400)

    def test_snapshot_shape_and_numbers(self):
        source = MemoryMetricsSource(
            [{"company": "acme", "status": "failed", "failed_step": "scenes", "render_wait_seconds": 0},
             {"company": "acme", "status": "needs_review", "render_wait_seconds": 30},
             {"company": "acme", "status": "completed", "render_wait_seconds": 10},
             {"company": "beta", "status": "failed", "failed_step": "voice"},
             {"company": "acme", "status": "generating_scenes"}],
            [{"company": "acme", "category": "video_sec", "quantity": 15, "actual_cost": 1.5, "status": "Reconciled"},
             {"company": "acme", "category": "tts_char", "quantity": 400, "actual_cost": 0.01, "status": "Reconciled"},
             {"company": "acme", "category": "stt_sec", "quantity": 90, "actual_cost": 0.009, "status": "Reconciled"},
             {"company": "acme", "category": "video_sec", "quantity": 99, "actual_cost": 9, "status": "Released"}])
        snap = build_snapshot(source, "acme", 30, now=1.8e9)
        self.assertEqual((snap["video_seconds_generated"], snap["tts_characters"], snap["stt_minutes"]), (15.0, 400, 1.5))
        self.assertEqual(snap["cost"]["total"], 1.519)
        self.assertEqual(snap["jobs"], {"total": 4, "completed": 1, "needs_review": 1, "failed": 1, "cancelled": 0,
                                        "active": 1})
        self.assertEqual(snap["failures_by_step"], {"scenes": 1})
        self.assertEqual(snap["render_queue_wait"], {"jobs": 2, "average_seconds": 20.0, "max_seconds": 30.0})
        self.assertEqual(snap["scope"], "company")
        self.assertEqual(build_snapshot(source, None, 30, now=1.8e9)["failures_by_step"], {"scenes": 1, "voice": 1})
        json.dumps(snap)                                              # plain numbers only

    def test_the_observability_registry_can_call_it(self):
        import inspect

        from reckon_sales_agent.media.video import metrics
        self.assertIn("company", inspect.signature(metrics.video_metrics_snapshot).parameters)


class PlatformVersionTests(Base):
    def approved_video(self):
        job = self.job(self.finished())
        self.w.service.decide_approval("acme", MGR, job["asset"], 1, "approve")
        return job["asset"]

    def test_a_platform_version_is_a_new_pending_revision_of_the_same_asset(self):
        asset = self.approved_video()
        queued = self.svc.queue_platform_version("acme", USR, asset, 1, "instagram_feed", "pad")
        self.assertEqual((queued["width"], queued["height"], queued["status"]), (720, 900, "queued"))
        self.assertEqual(self.w.vqueue.pop()[1], "resize:1:instagram_feed:pad:" + USR)
        self.assertEqual(self.svc.run_platform_version(asset, 1, "instagram_feed", "pad", USR), "needs_review")
        rows = sorted(self.w.repo.revisions(asset), key=lambda r: r["revision"])
        self.assertEqual([r["revision"] for r in rows], [1, 2])
        self.assertEqual((rows[1]["approval_status"], rows[1]["width"], rows[1]["height"]),
                         ("pending_approval", 720, 900))
        self.assertEqual(rows[0]["approval_status"], "approved")        # the original is untouched

    def test_guards(self):
        asset = self.approved_video()
        with self.assertRaises(ValidationFailed):
            self.svc.queue_platform_version("acme", USR, asset, 1, "myspace")
        with self.assertRaises(ValidationFailed):
            self.svc.queue_platform_version("acme", USR, asset, 1, "reels", "stretch")
        with self.assertRaises(ValidationFailed):
            self.svc.queue_platform_version("acme", USR, asset, 7, "reels")
        with self.assertRaises(PermissionDenied):
            self.svc.queue_platform_version("beta", "usr@beta", asset, 1, "reels")       # another company's video
        self.assertEqual(self.svc.run_platform_version(asset, 1, "reels", "pad", "usr@beta"), "failed")

    def test_unapproved_source_is_refused_and_a_busy_render_tries_again(self):
        asset = self.job(self.finished())["asset"]
        with self.assertRaises(ValidationFailed):
            self.svc.queue_platform_version("acme", USR, asset, 1, "reels")
        approved = self.approved_video()
        self.w.lock.acquire("another", 600)
        self.assertEqual(self.svc.run_platform_version(approved, 1, "square", "crop", USR), "waiting")
        self.assertEqual(self.w.vqueue[-1][1], "resize:1:square:crop:" + USR)


if __name__ == "__main__":
    unittest.main()
