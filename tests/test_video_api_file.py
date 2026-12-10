"""video_file: type, disposition, Range, tenant checks, and nothing leaked (no bench)."""
import unittest

from video_fakes import ADMIN, NOBODY, USER, FakeVideoMediaService, FrappeThrow, api  # noqa: I001


def body(resp):
    return b"".join(resp.chunks)


class VideoFileTests(unittest.TestCase):
    def test_streams_the_whole_file_inline_with_safe_headers(self):
        with api() as (mod, _v, media, _s):
            media.add_video("V1", filename='my "ad".mp4')
            resp = mod.video_file("V1")
            self.assertEqual((resp.status, resp.mimetype), (200, "video/mp4"))
            self.assertEqual(body(resp), b"0123456789")
            self.assertTrue(resp.headers["Content-Disposition"].startswith("inline;"))
            self.assertNotIn('"ad"', resp.headers["Content-Disposition"])
            self.assertEqual(resp.headers["Accept-Ranges"], "bytes")
            self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(resp.headers["Cache-Control"], "private, no-store")
            self.assertEqual(sorted(resp.headers), sorted(set(resp.headers)))

    def test_download_flag_and_unknown_types_are_attachments(self):
        with api() as (mod, _v, media, _s):
            media.add_video("V1")
            media.add_video("V2", mime="text/html", filename="x.html")
            self.assertTrue(mod.video_file("V1", download=1).headers["Content-Disposition"].startswith("attachment"))
            odd = mod.video_file("V2")
            self.assertEqual(odd.mimetype, "application/octet-stream")
            self.assertTrue(odd.headers["Content-Disposition"].startswith("attachment"))

    def test_nothing_secret_is_in_the_headers_or_body(self):
        with api() as (mod, _v, media, _s):
            media.add_video("V1")
            resp = mod.video_file("V1")
            blob = repr(resp.headers) + body(resp).decode("latin-1")
            for word in ("DRIVEID", "SECRET", "googleapis", "token", "Bearer"):
                self.assertNotIn(word, blob)

    def test_pictures_are_not_served_as_videos(self):
        with api() as (mod, _v, media, _s):
            media.add_asset("Acme", "P1")
            with self.assertRaises(FrappeThrow):
                mod.video_file("P1")

    def test_another_company_and_no_role_are_refused_before_the_file_is_opened(self):
        media = FakeVideoMediaService()
        media.add_video("V1")
        with api(media=media, company="Other") as (mod, *_):
            with self.assertRaises(FrappeThrow):
                mod.video_file("V1")
        self.assertNotIn("open", [c[0] for c in media.calls])
        with api(media=media, roles=NOBODY) as (mod, *_):
            with self.assertRaises(FrappeThrow):
                mod.video_file("V1")

    def test_bad_names_are_refused(self):
        with api() as (mod, *_):
            for bad in ("", "../etc/passwd", "a" * 300):
                with self.assertRaises(FrappeThrow):
                    mod.video_file(bad)

    def test_range_requests(self):
        cases = (("bytes=2-5", 206, b"2345", "bytes 2-5/10"), ("bytes=7-", 206, b"789", "bytes 7-9/10"),
                 ("bytes=-3", 206, b"789", "bytes 7-9/10"), ("bytes=0-0", 206, b"0", "bytes 0-0/10"),
                 ("bytes=5-99", 206, b"56789", "bytes 5-9/10"))
        for header, status, data, content_range in cases:
            media = FakeVideoMediaService()
            media.add_video("V1")
            real_open = media.open_asset

            def open_with_size(company, user, asset, _o=real_open):
                class Opened:
                    size = 10
                    chunks = _o(company, user, asset)
                return Opened()

            media.open_asset = open_with_size
            with api(media=media, roles=USER, range_header=header) as (mod, *_):
                resp = mod.video_file("V1")
                self.assertEqual((resp.status, body(resp)), (status, data), header)
                self.assertEqual(resp.headers["Content-Range"], content_range, header)
                self.assertEqual(resp.headers["Content-Length"], str(len(data)), header)

    def test_unsatisfiable_and_odd_ranges(self):
        media = FakeVideoMediaService()
        media.add_video("V1")
        real_open = media.open_asset
        media.open_asset = lambda c, u, a: type("O", (), {"size": 10, "chunks": real_open(c, u, a)})()
        with api(media=media, range_header="bytes=50-") as (mod, *_):
            resp = mod.video_file("V1")
            self.assertEqual(resp.status, 416)
        for header in ("bytes=1-2,4-5", "items=1-2", "bytes=9-2", "garbage"):
            with api(media=media, range_header=header) as (mod, *_):
                self.assertEqual(mod.video_file("V1").status, 200, header)

    def test_range_without_a_known_size_still_works_for_open_ended_ranges(self):
        with api(range_header="bytes=2-5", roles=ADMIN) as (mod, _v, media, _s):
            media.add_video("V1")
            resp = mod.video_file("V1")
            self.assertEqual((resp.status, body(resp)), (206, b"2345"))
            self.assertTrue(resp.headers["Content-Range"].endswith("/*"))


if __name__ == "__main__":
    unittest.main()
