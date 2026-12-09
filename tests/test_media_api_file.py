"""asset_file: streams from the service with the right type and safe headers; leaks nothing (no bench)."""
import unittest

from media_fakes import USER, FakeMediaService, FrappeThrow, api


class AssetFileTests(unittest.TestCase):
    def setUp(self):
        self.svc = FakeMediaService()
        self.svc.add_asset("Acme", "A1", mime="image/png", filename="oil banner.png")

    def test_an_image_is_shown_inline_with_its_own_type(self):
        with api(service=self.svc, roles=USER) as (mod, _, _):
            r = mod.asset_file("A1")
            self.assertEqual(r.mimetype, "image/png")
            self.assertEqual(b"".join(r.chunks), b"\x89PNG-bytes")
            self.assertTrue(r.headers["Content-Disposition"].startswith('inline; filename="oil banner.png"'))
            self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
            self.assertIn("no-store", r.headers["Cache-Control"])

    def test_download_forces_an_attachment(self):
        with api(service=self.svc) as (mod, _, _):
            self.assertTrue(mod.asset_file("A1", download=1).headers["Content-Disposition"].startswith("attachment"))

    def test_an_unexpected_type_is_never_shown_in_the_browser(self):
        self.svc.add_asset("Acme", "H1", mime="text/html", filename="x.html")
        with api(service=self.svc) as (mod, _, _):
            r = mod.asset_file("H1")
            self.assertEqual(r.mimetype, "application/octet-stream")
            self.assertTrue(r.headers["Content-Disposition"].startswith("attachment"))

    def test_the_file_name_cannot_break_the_header(self):
        self.svc.add_asset("Acme", "N1", filename='a"\r\nSet-Cookie: x=1.png')
        with api(service=self.svc) as (mod, _, _):
            cd = mod.asset_file("N1").headers["Content-Disposition"]
            self.assertNotIn("\r", cd)
            self.assertNotIn("\n", cd)
            self.assertEqual(cd.count('"'), 2)

    def test_nothing_internal_reaches_the_response(self):
        with api(service=self.svc) as (mod, _, _):
            r = mod.asset_file("A1")
            blob = repr(r.headers) + r.mimetype
            for secret in ("DRIVEID-SECRET", "token", "googleapis", "signed", "Authorization"):
                self.assertNotIn(secret, blob)

    def test_permission_is_checked_before_the_file_is_opened(self):
        with api(service=self.svc, roles={"Guest"}) as (mod, svc, _):
            with self.assertRaises(FrappeThrow):
                mod.asset_file("A1")
            self.assertEqual(svc.calls, [])
        with api(service=self.svc, company="Other") as (mod, svc, _):
            with self.assertRaises(FrappeThrow):
                mod.asset_file("A1")
            self.assertNotIn("open", [c[0] for c in svc.calls])

    def test_the_service_can_return_bytes_or_an_object_holding_a_stream(self):
        class Opened:
            stream = iter([b"ab", b"cd"])

        self.svc.open_asset = lambda c, u, a: Opened()
        with api(service=self.svc) as (mod, _, _):
            self.assertEqual(b"".join(mod.asset_file("A1").chunks), b"abcd")
        self.svc.open_asset = lambda c, u, a: b"xyz"
        with api(service=self.svc) as (mod, _, _):
            self.assertEqual(b"".join(mod.asset_file("A1").chunks), b"xyz")


if __name__ == "__main__":
    unittest.main()
