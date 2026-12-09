import struct
import unittest
import zlib

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media import budget as bud
from reckon_sales_agent.media.quality import (
    FAIL,
    PASS,
    WARN,
    brand_colour_share,
    check_image,
    decode_png_pixels,
    facts_of,
    parse_hex,
    sniff,
)
from reckon_sales_agent.media.usage_media import overview
from reckon_sales_agent.providers.media.fake import make_png


def png_rgba(width, height, rgba, filter_type=0):
    row = bytes(rgba) * width
    raw = b"".join(bytes([filter_type]) + row for _ in range(height))
    if filter_type == 2:      # "up" filter: first row stored as is, later rows store zero deltas
        raw = bytes([2]) + row + (bytes([2]) + bytes(len(row))) * (height - 1)

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def status(report, name):
    return next(c.status for c in report.checks if c.name == name)


class SniffTests(unittest.TestCase):
    def test_png_dimensions(self):
        self.assertEqual(sniff(make_png(30, 20, (0, 0, 0))), ("image/png", 30, 20))

    def test_jpeg_dimensions(self):
        sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, 40, 60, 3) + b"\x00" * 10
        jpeg = b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 4) + b"ab" + sof + b"\xff\xd9"
        self.assertEqual(sniff(jpeg), ("image/jpeg", 60, 40))

    def test_webp_dimensions_lossy_lossless_extended(self):
        vp8x = b"RIFF" + b"\0\0\0\0" + b"WEBP" + b"VP8X" + b"\0" * 8 + (99).to_bytes(3, "little") + (49).to_bytes(3, "little")
        self.assertEqual(sniff(vp8x), ("image/webp", 100, 50))
        bits = (199) | (99 << 14)
        vp8l = b"RIFF" + b"\0\0\0\0" + b"WEBP" + b"VP8L" + b"\0" * 5 + bits.to_bytes(4, "little")
        self.assertEqual(sniff(vp8l), ("image/webp", 200, 100))
        vp8 = b"RIFF" + b"\0\0\0\0" + b"WEBP" + b"VP8 " + b"\0" * 10 + struct.pack("<HH", 320, 240)
        self.assertEqual(sniff(vp8), ("image/webp", 320, 240))

    def test_rejects_non_images(self):
        for data in (b"", b"GIF89a....", b"<html>", b"\x89PNG\r\n\x1a\n" + b"x" * 4):
            with self.assertRaises(ValidationFailed):
                sniff(data)


class CheckTests(unittest.TestCase):
    def test_good_image_passes_everything(self):
        data = make_png(512, 512, (10, 20, 30))
        facts, report = check_image(data, "1:1")
        self.assertTrue(report.passed)
        self.assertEqual(report.notes(), [])
        self.assertEqual((facts.width, facts.height, facts.size), (512, 512, len(data)))

    def test_not_an_image_fails_with_plain_words(self):
        facts, report = check_image(b"hello", "1:1")
        self.assertIsNone(facts)
        self.assertFalse(report.passed)
        self.assertIn("usable picture", report.notes()[0])

    def test_dimension_edges(self):
        for side, expected in ((255, FAIL), (256, PASS)):
            _f, report = check_image(make_png(side, side, (1, 1, 1)), "1:1")
            self.assertEqual(status(report, "dimensions"), expected, side)
        _f, report = check_image(make_png(8193, 300, (1, 1, 1)), "16:9")
        self.assertEqual(status(report, "dimensions"), FAIL)
        _f, report = check_image(make_png(20, 20, (1, 1, 1)), "1:1", min_side=16)
        self.assertEqual(status(report, "dimensions"), PASS)

    def test_aspect_ratio_pass_warn_fail(self):
        for w, h, ratio, expected in ((512, 512, "1:1", PASS), (512, 500, "1:1", PASS), (512, 480, "1:1", WARN),
                                      (1024, 1536, "4:5", WARN), (1536, 1024, "9:16", FAIL), (1536, 1024, "1.91:1", WARN),
                                      (1080, 1920, "9:16", PASS), (1920, 1080, "16:9", PASS)):
            _f, report = check_image(make_png(w, h, (1, 1, 1)), ratio)
            self.assertEqual(status(report, "aspect_ratio"), expected, (w, h, ratio))

    def test_duplicate_hash_fails(self):
        data = make_png(300, 300, (5, 5, 5))
        facts = facts_of(data)
        _f, report = check_image(data, "1:1", {facts.sha256})
        self.assertEqual(status(report, "duplicate"), FAIL)
        self.assertFalse(report.passed)
        _f, report = check_image(data, "1:1", {"0" * 64})
        self.assertEqual(status(report, "duplicate"), PASS)

    def test_size_limit(self):
        data = make_png(300, 300, (5, 5, 5))
        facts, report = check_image(data + b"\0" * (21 * 1024 * 1024), "1:1")
        self.assertEqual(status(report, "size"), FAIL)


class BrandColourTests(unittest.TestCase):
    def test_hex_parsing(self):
        self.assertEqual(parse_hex("#ff0000"), (255, 0, 0))
        self.assertEqual(parse_hex("0f0"), (0, 255, 0))
        for bad in ("", "blue", "#12", "#GGGGGG"):
            self.assertIsNone(parse_hex(bad))

    def test_png_pixels_decoded_rgb_rgba_and_up_filter(self):
        rgb = decode_png_pixels(make_png(40, 30, (9, 8, 7)))
        self.assertTrue(rgb and set(rgb) == {(9, 8, 7)})
        rgba = decode_png_pixels(png_rgba(10, 10, (1, 2, 3, 255)))
        self.assertTrue(rgba and set(rgba) == {(1, 2, 3)})
        up = decode_png_pixels(png_rgba(10, 10, (1, 2, 3, 255), filter_type=2))
        self.assertTrue(up and set(up) == {(1, 2, 3)})

    def test_decoder_refuses_what_it_cannot_read_cheaply(self):
        self.assertIsNone(decode_png_pixels(make_png(3000, 2000, (0, 0, 0))))
        self.assertIsNone(decode_png_pixels(b"\x89PNG\r\n\x1a\n" + b"junk" * 10))

    def test_brand_colour_present_or_absent(self):
        blue = make_png(300, 300, (0, 0, 255))
        _f, report = check_image(blue, "1:1", brand_colours=["#0000FF"])
        self.assertEqual(status(report, "brand_colours"), PASS)
        _f, report = check_image(blue, "1:1", brand_colours=["#FF0000"])
        self.assertEqual(status(report, "brand_colours"), WARN)
        self.assertIn("brand colours", report.notes()[0])
        self.assertTrue(report.passed)                   # a colour warning never blocks approval
        self.assertEqual(brand_colour_share([(0, 0, 250)], [(0, 0, 255)]), 1.0)
        self.assertEqual(brand_colour_share([], [(0, 0, 255)]), 0.0)

    def test_colour_check_unavailable_for_jpeg_says_so(self):
        sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, 400, 400, 3) + b"\x00" * 10
        jpeg = b"\xff\xd8" + sof + b"\xff\xd9"
        _f, report = check_image(jpeg, "1:1", brand_colours=["#0000FF"])
        self.assertEqual(status(report, "brand_colours"), WARN)

    def test_logo_requirement_is_a_note_for_a_person_not_a_pass(self):
        _f, report = check_image(make_png(300, 300, (1, 1, 1)), "1:1", logo_required=True)
        self.assertEqual(status(report, "logo"), WARN)
        self.assertIn("logo", report.notes()[0].lower())


class MemStore:
    def __init__(self):
        self.items = {}

    def lock(self, company):
        import contextlib
        return contextlib.nullcontext()

    def rows(self, company, period):
        return [r for r in self.items.values() if r.company == company and r.period == period]

    def add(self, row):
        row.name = f"u{len(self.items) + 1}"
        self.items[row.name] = row
        return row.name

    def get(self, name):
        return self.items.get(name)

    def update(self, name, **fields):
        for k, v in fields.items():
            setattr(self.items[name], k, v)


class BudgetMathTests(unittest.TestCase):
    def setUp(self):
        self.store = MemStore()

    def reserve(self, job, amount, limit=1.0, company="acme", **kw):
        return bud.reserve(self.store, company, job, "2026-12", "openai", "m", amount, limit, **kw)

    def test_reserve_counts_estimate_then_reconcile_counts_actual(self):
        usage = self.reserve("j1", 0.40)
        self.assertEqual(bud.spent(self.store, "acme", "2026-12"), 0.40)
        bud.reconcile(self.store, usage, 0.30)
        self.assertEqual(bud.spent(self.store, "acme", "2026-12"), 0.30)
        self.assertEqual(bud.remaining(self.store, "acme", "2026-12", 1.0), 0.70)

    def test_cannot_exceed_monthly_limit_and_exact_limit_is_allowed(self):
        self.reserve("j1", 0.5)
        self.reserve("j2", 0.5)
        with self.assertRaises(bud.BudgetExceeded):
            self.reserve("j3", 0.01)

    def test_job_limit(self):
        with self.assertRaises(bud.BudgetExceeded):
            self.reserve("j1", 0.5, job_limit=0.4)
        self.reserve("j2", 0.4, job_limit=0.4)

    def test_reserve_is_idempotent_per_job(self):
        a = self.reserve("j1", 0.5)
        b = self.reserve("j1", 0.5)
        self.assertEqual(a, b)
        self.assertEqual(len(self.store.items), 1)

    def test_release_frees_budget_and_new_reservation_possible(self):
        usage = self.reserve("j1", 0.9)
        bud.release(self.store, usage)
        self.assertEqual(bud.spent(self.store, "acme", "2026-12"), 0)
        self.reserve("j1", 0.9)                       # a released job may reserve again

    def test_reconciled_row_cannot_be_released_or_reconciled_twice(self):
        usage = self.reserve("j1", 0.5)
        bud.reconcile(self.store, usage, 0.4)
        bud.release(self.store, usage)
        bud.reconcile(self.store, usage, 9.0)
        self.assertEqual(self.store.get(usage).actual_cost, 0.4)
        self.assertEqual(self.store.get(usage).status, bud.RECONCILED)

    def test_companies_and_months_are_separate(self):
        self.reserve("j1", 1.0)
        self.reserve("j2", 1.0, company="beta")
        bud.reserve(self.store, "acme", "j3", "2027-01", "openai", "m", 1.0, 1.0)

    def test_negative_estimate_rejected(self):
        with self.assertRaises(ValidationFailed):
            self.reserve("j1", -1)

    def test_overview_totals_match_sum_of_jobs(self):
        a = self.reserve("j1", 0.30, limit=5)
        b = self.reserve("j2", 0.30, limit=5)
        self.reserve("j3", 0.30, limit=5)
        bud.reconcile(self.store, a, 0.25)
        bud.reconcile(self.store, b, 0.35)
        bud.release(self.store, self.reserve("j4", 0.1, limit=5))
        data = overview(self.store, "acme", "2026-12", 5.0)
        self.assertAlmostEqual(data["total_counted"], 0.25 + 0.35 + 0.30)
        self.assertAlmostEqual(data["actual"], 0.60)
        self.assertAlmostEqual(data["difference_vs_estimate"], 0.0)
        self.assertEqual((data["images"], data["released"]), (2, 1))
        self.assertAlmostEqual(data["remaining"], 5.0 - 0.90)


if __name__ == "__main__":
    unittest.main()
