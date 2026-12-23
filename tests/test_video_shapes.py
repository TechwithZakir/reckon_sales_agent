"""Every shape offered in Video Studio is accepted by each step, and its label says the ratio and the size."""
import re
import unittest
from pathlib import Path
from typing import get_args

from reckon_sales_agent.contracts.video import VideoAspect
from reckon_sales_agent.media.video import html_scenes, presets
from reckon_sales_agent.media.video.ffmpeg import DIMENSIONS
from reckon_sales_agent.media.video.quality import ASPECTS
from reckon_sales_agent.providers.video_fake import FAKE_SIZES

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "reckon_sales_agent/reckon_sales_agent/page/video_studio/video_studio.js").read_text(encoding="utf-8")
OFFERED = PAGE.split("const SHAPES = [")[1].split("];")[0]


class ShapeTests(unittest.TestCase):
    def test_the_screen_offers_exactly_the_shapes_every_step_knows(self):
        offered = {shape for shape, _label in re.findall(r'\["([\d:]+)", __\("([^"]+)"\)\]', OFFERED)}
        self.assertEqual(offered, {"9:16", "4:5", "1:1", "16:9"})
        for known in (get_args(VideoAspect), html_scenes.SHAPES, DIMENSIONS, ASPECTS, FAKE_SIZES):
            self.assertEqual(offered, set(known))

    def test_each_label_shows_the_ratio_and_the_real_size(self):
        for shape, label in re.findall(r'\["([\d:]+)", __\("([^"]+)"\)\]', OFFERED):
            width, height = DIMENSIONS[shape]
            self.assertIn(f"{shape} ({width} x {height})", label)
            self.assertEqual(html_scenes.SHAPES[shape], (width, height))

    def test_every_placement_uses_an_offered_shape_at_the_same_size(self):
        for preset in presets.PLATFORMS.values():
            self.assertEqual(DIMENSIONS[preset.aspect_ratio], (preset.width, preset.height), preset.key)
            self.assertIn(f'["{preset.key}", ', PAGE)


if __name__ == "__main__":
    unittest.main()
