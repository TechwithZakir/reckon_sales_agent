"""The brand logo: what is accepted, where it is saved, and that a required logo really lands on new pictures."""
import base64
import io
import unittest
from pathlib import Path

from media_world import World

from reckon_sales_agent.contracts.errors import StorageNotConnected, ValidationFailed
from reckon_sales_agent.contracts.media import MediaGenerationRequest
from reckon_sales_agent.media import brand_logo, imaging

try:
    from PIL import Image
except ImportError:          # the CI unit job does not install Pillow; the checks that need no picture still run
    Image = None
needs_pillow = unittest.skipUnless(Image, "Pillow not installed")

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
RED = (255, 0, 0, 255)


def picture(size=(64, 32), colour=RED, fmt="PNG"):
    out = io.BytesIO()
    Image.new("RGBA" if fmt != "JPEG" else "RGB", size, colour if fmt != "JPEG" else colour[:3]).save(out, fmt)
    return out.getvalue()


@needs_pillow
class CheckTests(unittest.TestCase):
    def test_png_jpeg_and_webp_become_a_plain_png(self):
        for fmt in ("PNG", "JPEG", "WEBP"):
            self.assertEqual(brand_logo.clean_logo(picture(fmt=fmt))[:4], b"\x89PNG", fmt)

    def test_other_content_is_refused_whatever_it_is_called(self):
        for data in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"GIF89a" + b"0" * 40, b"",
                     b"\x89PNG\r\n\x1a\n broken", picture(size=(8, 8)), picture(size=(5000, 20))):
            with self.assertRaises(ValidationFailed):
                brand_logo.clean_logo(data)
        with self.assertRaises(ValidationFailed):
            brand_logo.clean_logo(b"\x89PNG" + b"0" * brand_logo.MAX_LOGO_BYTES)

    def test_upload_text_is_decoded_and_limited(self):
        data = picture()
        self.assertEqual(brand_logo.decode_upload("data:image/png;base64," + base64.b64encode(data).decode()), data)
        for bad in ("", "data:image/png;base64,", "not base64 !!", "A" * (brand_logo.MAX_LOGO_BYTES * 2)):
            with self.assertRaises(ValidationFailed):
                brand_logo.decode_upload(bad)


@needs_pillow
class SaveTests(unittest.TestCase):
    def setUp(self):
        self.world = World()
        self.addCleanup(self.world.cleanup)

    def test_saved_to_the_companys_drive_and_no_temporary_file_stays(self):
        w = self.world
        file_id = brand_logo.save_logo("acme", picture(), w.storage, w.workspaces)
        self.assertEqual(b"".join(w.storage.open_stream("acme", file_id))[:4], b"\x89PNG")
        with self.assertRaises(Exception):  # noqa: B017 - any refusal: another Company's file
            b"".join(w.storage.open_stream("beta", file_id))
        self.assertEqual([p for p in Path(w.tmp.name, "scratch").rglob("*.png")], [])

    def test_without_drive_it_says_so_in_plain_words(self):
        class NoDrive:
            def connection_status(self, company):
                return "missing"

        with self.assertRaises(StorageNotConnected) as caught:
            brand_logo.save_logo("acme", picture(), NoDrive(), self.world.workspaces)
        self.assertIn("Google Drive", caught.exception.message_for_user)


@needs_pillow
class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.world = World(allow_fake=True)
        self.addCleanup(self.world.cleanup)

    def make(self, **brand):
        w = self.world
        logo = brand_logo.save_logo("acme", picture(), w.storage, w.workspaces)
        w.repo.brands["acme"] = {"logo_drive_file_id": logo, "logo_position": "top_left", "logo_scale_pct": 40,
                                 "logo_margin_pct": 0, **brand}
        ref = w.service.create_generation("acme", "usr@acme", MediaGenerationRequest(brief="a cup of tea on a table"))
        w.run_queue()
        return w.repo.jobs[ref.job_id]

    def pixels(self, job):
        data = b"".join(self.world.service.open_asset("acme", "usr@acme", job["asset"]))
        return Image.open(io.BytesIO(data)).convert("RGBA")

    def test_a_required_logo_is_on_the_picture_at_the_chosen_place_and_width(self):
        job = self.make(logo_required=1)
        image = self.pixels(job)
        left, top, width, height = imaging.logo_box(image.size, (64, 32), "top_left", 40, 0)
        self.assertLess(left, image.width / 4)
        self.assertEqual(width, round(image.width * 0.4))
        for point in ((left, top), (left + width - 1, top + height - 1)):
            self.assertEqual(image.getpixel(point), RED, point)
        self.assertNotEqual(image.getpixel((image.width - 1, image.height - 1)), RED)
        revision = self.world.repo.get_revision(job["asset"], job["revision"])
        self.assertEqual((revision["quality_status"], revision["human_review_required"]), ("passed", 0))

    def test_without_the_tick_no_logo_is_added(self):
        job = self.make(logo_required=0)
        image = self.pixels(job)
        left, top, _w, _h = imaging.logo_box(image.size, (64, 32), "top_left", 40, 0)
        self.assertNotEqual(image.getpixel((left, top)), RED)

    def test_a_logo_that_cannot_be_read_fails_before_anything_is_spent(self):
        w = self.world
        w.repo.brands["acme"] = {"logo_drive_file_id": "missing-file-000000", "logo_required": 1}
        ref = w.service.create_generation("acme", "usr@acme", MediaGenerationRequest(brief="a cup of tea"))
        w.run_queue()
        self.assertEqual(w.repo.jobs[ref.job_id]["status"], "failed")
        self.assertEqual(w.providers.made, [])


class WiringTests(unittest.TestCase):
    def test_the_endpoints_are_for_managers_and_read_only_the_companys_own_file(self):
        api = (APP / "api_v1_media.py").read_text(encoding="utf-8")
        for name in ("upload_brand_logo", "use_business_logo"):
            body = api.split(f"def {name}(")[1].split("@frappe.whitelist")[0]
            self.assertIn("_require_manager()", body, name)
        record = (APP / "media" / "business_logo_frappe.py").read_text(encoding="utf-8")
        self.assertIn('"attached_to_name": company', record)
        self.assertIn('("/files/", "/private/files/")', record)
        self.assertNotIn("requests", record)
        self.assertNotIn(".insert(", record)


if __name__ == "__main__":
    unittest.main()
