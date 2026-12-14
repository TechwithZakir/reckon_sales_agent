"""Platform sizes, resizing, logo overlay and perceptual hash (blueprint 7.1, 7.3). Pillow tests skip without Pillow."""

import io
import unittest

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media import imaging
from reckon_sales_agent.media.quality import check_image, facts_of
from reckon_sales_agent.providers.media.fake import make_png

try:
    from PIL import Image
except ImportError:          # CI unit job may not install Pillow; the maths tests below still run
    Image = None

needs_pillow = unittest.skipUnless(Image, "Pillow not installed")


def gradient(width, height, flip=False):
    image = Image.new("RGB", (width, height))
    pixels = image.load()
    for x in range(width):
        for y in range(height):
            value = int(255 * (x / max(width - 1, 1)))
            pixels[x, y] = (255 - value if flip else value, 40, 90)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


class PresetTests(unittest.TestCase):
    def test_every_media_studio_ratio_and_platform_has_a_preset(self):
        ratios = {p.aspect for p in imaging.PRESETS.values()}
        self.assertEqual(ratios, {"1:1", "4:5", "9:16", "16:9", "1.91:1"})
        for platform in ("instagram", "facebook", "linkedin", "whatsapp"):
            self.assertTrue(imaging.expand_targets([platform]))

    def test_preset_sizes_match_their_stated_ratio(self):
        from reckon_sales_agent.media.quality import RATIOS
        for p in imaging.PRESETS.values():
            self.assertAlmostEqual(p.ratio, RATIOS[p.aspect], delta=RATIOS[p.aspect] * 0.01, msg=p.key)

    def test_expand_dedupes_and_bounds(self):
        keys = [p.key for p in imaging.expand_targets(["instagram", "instagram_feed", "square"])]
        self.assertEqual(keys, ["instagram_feed", "instagram_story", "square"])
        with self.assertRaises(ValidationFailed):
            imaging.expand_targets([])
        with self.assertRaises(ValidationFailed):
            imaging.expand_targets(list(imaging.PRESETS)[:7])
        with self.assertRaises(ValidationFailed):
            imaging.preset("../etc")

    def test_crop_box_keeps_ratio_and_centres(self):
        self.assertEqual(imaging.crop_box(200, 100, 1.0), (50, 0, 150, 100))
        self.assertEqual(imaging.crop_box(100, 200, 1.0), (0, 50, 100, 150))
        self.assertEqual(imaging.crop_box(100, 200, 1.0, "top"), (0, 0, 100, 100))
        with self.assertRaises(ValidationFailed):
            imaging.crop_box(0, 10, 1.0)

    def test_crop_loss_says_when_to_pad_instead(self):
        self.assertEqual(imaging.crop_loss(100, 100, 1.0), 0.0)
        self.assertGreater(imaging.crop_loss(100, 100, 9 / 16), 0.30)      # square to story throws away 44%
        self.assertLess(imaging.crop_loss(1080, 1350, 1.0), 0.30)


class LogoBoxTests(unittest.TestCase):
    def test_logo_stays_inside_the_safe_margin_in_every_corner(self):
        base, logo = (1000, 800), (400, 200)
        for position in imaging.LOGO_POSITIONS:
            x, y, w, h = imaging.logo_box(base, logo, position, 18, 5)
            margin = round(800 * 0.05)
            self.assertGreaterEqual(x, margin if position != "centre" else 0)
            self.assertGreaterEqual(y, margin if position != "centre" else 0)
            self.assertLessEqual(x + w, 1000 - (margin if position != "centre" else 0))
            self.assertLessEqual(y + h, 800 - (margin if position != "centre" else 0))
            self.assertAlmostEqual(w / h, 2.0, delta=0.05)               # shape kept

    def test_scale_and_margin_are_clamped(self):
        _x, _y, w, _h = imaging.logo_box((1000, 1000), (100, 100), "top_left", 500, 0)
        self.assertEqual(w, 400)                                          # 40% cap
        x, y, *_ = imaging.logo_box((1000, 1000), (100, 100), "top_left", 1, 0)
        self.assertEqual((x, y), (20, 20))                                # 2% minimum margin

    def test_tiny_picture_shrinks_the_logo_to_fit(self):
        x, y, w, h = imaging.logo_box((40, 40), (400, 400), "bottom_right", 40, 20)
        self.assertGreaterEqual(x, 8)
        self.assertLessEqual(x + w, 32)
        self.assertLessEqual(y + h, 32)

    def test_bad_position_refused(self):
        with self.assertRaises(ValidationFailed):
            imaging.logo_box((100, 100), (10, 10), "middle-ish", 18, 5)


@needs_pillow
class PixelTests(unittest.TestCase):
    def test_resize_hits_the_preset_size_and_leaves_the_source_alone(self):
        source = gradient(800, 800)
        before = bytes(source)
        for key in ("instagram_story", "linkedin_post", "square"):
            target = imaging.preset(key)
            data, mime, method = imaging.resize_to_preset(source, target)
            self.assertEqual(mime, "image/png")
            facts = facts_of(data)
            self.assertEqual((facts.width, facts.height), (target.width, target.height))
            self.assertIn(method, ("crop_centre", "pad_background"))
        self.assertEqual(source, before)

    def test_auto_pads_when_cropping_would_lose_too_much(self):
        _data, _mime, method = imaging.resize_to_preset(gradient(400, 400), imaging.preset("story_9_16"))
        self.assertEqual(method, "pad_background")
        _data, _mime, method = imaging.resize_to_preset(gradient(1000, 1000), imaging.preset("portrait_4_5"))
        self.assertEqual(method, "crop_centre")

    def test_resized_output_passes_the_aspect_check_for_its_preset(self):
        for key in ("instagram_feed", "facebook_post", "whatsapp_status", "landscape_16_9"):
            target = imaging.preset(key)
            data, _m, _x = imaging.resize_to_preset(gradient(640, 640), target)
            _facts, report = check_image(data, target.aspect, min_side=16)
            self.assertTrue(report.passed, key)
            self.assertNotIn("close to, not exactly", " ".join(report.notes()))

    def test_unknown_method_and_garbage_are_refused(self):
        with self.assertRaises(ValidationFailed):
            imaging.resize_to_preset(gradient(64, 64), imaging.preset("square"), "stretch")
        with self.assertRaises(ValidationFailed):
            imaging.resize_to_preset(b"not an image", imaging.preset("square"))

    def test_logo_pixels_are_copied_not_redrawn_and_margin_is_kept_free(self):
        base = make_png(400, 400, (255, 255, 255))
        logo = make_png(100, 100, (200, 0, 0))
        out, mime = imaging.overlay_logo(base, logo, "bottom_right", 25, 10)
        self.assertEqual(mime, "image/png")
        picture = Image.open(io.BytesIO(out)).convert("RGB")
        x, y, w, h = imaging.logo_box((400, 400), (100, 100), "bottom_right", 25, 10)
        self.assertEqual(picture.getpixel((x + w // 2, y + h // 2)), (200, 0, 0))          # the logo, exact colour
        self.assertEqual(picture.getpixel((399, 399)), (255, 255, 255))                    # margin untouched
        self.assertEqual(picture.getpixel((5, 5)), (255, 255, 255))

    def test_decompression_bomb_is_refused_before_decoding(self):
        old = imaging.MAX_SOURCE_PIXELS
        imaging.MAX_SOURCE_PIXELS = 100
        try:
            with self.assertRaises(ValidationFailed):
                imaging.resize_to_preset(gradient(64, 64), imaging.preset("square"))
        finally:
            imaging.MAX_SOURCE_PIXELS = old

    def test_perceptual_hash_matches_resized_copies_and_separates_different_pictures(self):
        original = gradient(256, 256)
        small = imaging.resize_to_preset(original, imaging.SizePreset("t", "t", 90, 90, "1:1"))[0]
        other = gradient(256, 256, flip=True)
        h1, h2, h3 = (imaging.perceptual_hash(x) for x in (original, small, other))
        self.assertEqual(len(h1), 16)
        self.assertLessEqual(imaging.hamming(h1, h2), imaging.NEAR_DUPLICATE_BITS)
        self.assertGreater(imaging.hamming(h1, h3), imaging.NEAR_DUPLICATE_BITS)
        self.assertEqual(imaging.perceptual_hash(b"junk"), "")
        self.assertEqual(imaging.nearest(h1, {h3, h2}), imaging.hamming(h1, h2))
        self.assertEqual(imaging.nearest(h1, set()), 64)


if __name__ == "__main__":
    unittest.main()
