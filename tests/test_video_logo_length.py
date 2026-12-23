import unittest

from reckon_sales_agent.media.video.ffmpeg import FFmpegConfig, LogoSpec, build_overlay_filter


class LogoOverlayLengthTests(unittest.TestCase):
    def test_a_looped_logo_never_makes_the_video_longer(self):
        graph, _label = build_overlay_filter(FFmpegConfig("/usr/bin/ffmpeg", "/usr/bin/ffprobe"), 720, 1280, [], LogoSpec("logo.png", "top_right", 18))
        self.assertIn("overlay=", graph)
        self.assertIn(":shortest=1[ov]", graph)  # without it a 10 second video ran on for 10 minutes


if __name__ == "__main__":
    unittest.main()
