"""Background music: composed by the app, the right length, never clipping, and mixed by a fixed FFmpeg command."""
import io
import unittest
import wave
from array import array

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media.video import ffmpeg, music
from reckon_sales_agent.media.video.options import VideoOptions, parse_options
from reckon_sales_agent.media.video.quality import Expected, check_video

CFG = ffmpeg.FFmpegConfig(ffmpeg="/usr/bin/ffmpeg", ffprobe="/usr/bin/ffprobe")


def samples(data):
    with wave.open(io.BytesIO(data)) as handle:
        self_info = handle.getnchannels(), handle.getsampwidth(), handle.getframerate()
        return self_info, array("h", handle.readframes(handle.getnframes()))


class SynthesisTests(unittest.TestCase):
    def test_each_style_has_the_asked_length_fades_and_never_clips(self):
        made = []
        for style in music.STYLES:
            info, got = samples(music.compose(style, 3.5))
            self.assertEqual(info, (1, 2, music.RATE))
            self.assertEqual(len(got), round(3.5 * music.RATE), style)
            self.assertLessEqual(max(abs(v) for v in got), int(music.PEAK * 32767) + 1, style)
            self.assertGreater(max(abs(v) for v in got), 3000, style)            # it is not silence
            self.assertEqual((got[0], got[-1]), (0, 0), style)                   # fades in and out
            made.append(got.tobytes())
        self.assertEqual(len(set(made)), len(music.STYLES))

    def test_the_same_request_gives_the_same_sound(self):
        first = music.compose("upbeat", 2)
        music._loop.cache_clear()
        self.assertEqual(music.compose("upbeat", 2), first)

    def test_bad_choices_are_refused(self):
        for style, seconds in (("none", 5), ("jazz", 5), ("calm", 0), ("calm", 601)):
            with self.assertRaises(ValidationFailed):
                music.compose(style, seconds)


class OptionAndMixTests(unittest.TestCase):
    def test_none_is_the_default_and_the_choice_is_kept(self):
        self.assertEqual(parse_options({}).music, "none")
        self.assertEqual(VideoOptions.from_json(parse_options({"music": "calm"}).to_json()).music, "calm")
        with self.assertRaises(ValidationFailed):
            parse_options({"music": "../x"})

    def test_with_a_voice_the_music_is_ducked_under_it(self):
        args = ffmpeg.build_music_mix_args(CFG, "a.mp4", "music.wav", "b.mp4", 15, True)
        graph = args[args.index("-filter_complex") + 1]
        self.assertIn("sidechaincompress", graph)
        self.assertIn("volume=0.35", graph)
        self.assertEqual(args[args.index("-t") + 1], "15.000")
        self.assertEqual(args.count("-protocol_whitelist"), 2)

    def test_without_a_voice_it_plays_alone(self):
        args = ffmpeg.build_music_mix_args(CFG, "a.mp4", "music.wav", "b.mp4", 10, False)
        self.assertNotIn("sidechaincompress", args[args.index("-filter_complex") + 1])
        self.assertNotIn("[0:a]", args[args.index("-filter_complex") + 1])
        for bad in ("../music.wav", "http://x/y.wav", "music.mp4"):
            with self.assertRaises(ValidationFailed):
                ffmpeg.build_music_mix_args(CFG, "a.mp4", bad, "b.mp4", 10, False)

    def test_a_video_that_should_have_music_but_is_silent_fails_the_check(self):
        probe = ffmpeg.ProbeInfo(duration=10.0, width=720, height=1280, size=1000, has_video=True, has_audio=False,
                                 fps=30.0, video_codec="h264", pix_fmt="yuv420p")
        report = check_video(probe, Expected(seconds=10, aspect_ratio="9:16", scene_count=1, scenes_done=1,
                                             with_voiceover=False, with_music=True), None, None)
        self.assertIn("background music is missing", " ".join(report.notes()))


if __name__ == "__main__":
    unittest.main()
