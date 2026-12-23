"""Playing generated media: kinds, the content-type allowlist, byte ranges, and the playback endpoint's Company and
permission checks (no bench, no Drive: in-memory fakes)."""
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from media_fakes import USER, FakeMediaService, FrappeThrow, api

from reckon_sales_agent.media import playback as pb

ROOT = Path(__file__).resolve().parent.parent / "reckon_sales_agent"


class Opened:
    """What the service hands back for a stored file: a size and a stream of chunks."""

    def __init__(self, data: bytes, step: int = 4):
        self.size = len(data)
        self.stream = iter([data[i:i + step] for i in range(0, len(data), step)])


class PurePlaybackTests(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(pb.kind_for("image", "image/png"), "image")
        self.assertEqual(pb.kind_for("video", "video/mp4"), "video")
        self.assertEqual(pb.kind_for(None, "audio/mpeg"), "audio")
        self.assertEqual(pb.kind_for(None, "application/pdf"), "document")
        self.assertEqual(pb.kind_for(None, "", "clip.MP4"), "video")
        self.assertEqual(pb.kind_for(None, "", "x.bin"), "other")

    def test_allowlist_sends_only_known_types_inline(self):
        for mime in ("image/png", "video/mp4", "audio/mpeg", "application/pdf", "audio/wav"):
            self.assertEqual(pb.serve_type(mime), (mime, True))
        for mime in ("text/html", "image/svg+xml", "application/javascript", "", None, "video/x-flv"):
            self.assertEqual(pb.serve_type(mime), ("application/octet-stream", False), mime)

    def test_range_parsing(self):
        self.assertEqual(pb.parse_range("bytes=0-9", 100), (0, 9))
        self.assertEqual(pb.parse_range("bytes=10-", 100), (10, None))
        self.assertEqual(pb.parse_range("bytes=-20", 100), (80, 99))
        for bad in (None, "", "items=0-1", "bytes=5-2", "bytes=-", "bytes=0-1,4-5", "bytes=-0"):
            self.assertIsNone(pb.parse_range(bad, 100), bad)
        self.assertIsNone(pb.parse_range("bytes=-5", None))

    def test_range_plan(self):
        plan = pb.plan_range("bytes=2-5", 10, True)
        self.assertEqual((plan.status, plan.start, plan.end), (206, 2, 5))
        self.assertEqual(plan.headers["Content-Range"], "bytes 2-5/10")
        self.assertEqual(plan.headers["Content-Length"], "4")
        self.assertEqual(pb.plan_range("bytes=5-", 10, True).headers["Content-Range"], "bytes 5-9/10")
        self.assertEqual(pb.plan_range("bytes=0-999", 10, True).headers["Content-Range"], "bytes 0-9/10")
        self.assertEqual(pb.plan_range("bytes=50-", 10, True).status, 416)
        self.assertEqual(pb.plan_range("bytes=50-", 10, True).headers["Content-Range"], "bytes */10")
        self.assertEqual(pb.plan_range("bytes=2-5", 10, False).status, 200)     # downloads are never partial
        self.assertEqual(pb.plan_range(None, 10, True).headers["Content-Length"], "10")

    def test_slice_matches_python_slicing(self):
        data = bytes(range(50))
        chunks = [data[i:i + 7] for i in range(0, 50, 7)]
        for start, end in ((0, 0), (3, 20), (6, 7), (49, 49), (10, None), (0, 49)):
            got = b"".join(pb.slice_chunks(iter(chunks), start, end))
            self.assertEqual(got, data[start:(end + 1 if end is not None else None)], (start, end))

    def test_an_unknown_length_never_makes_a_broken_range_header(self):
        # Chrome asks "bytes=0-"; "bytes 0-/*" is not a valid answer and the player refuses the whole video
        plan = pb.plan_range("bytes=0-", None, True)
        self.assertEqual((plan.status, plan.headers), (200, {}))
        self.assertEqual(pb.plan_range("bytes=0-99", None, True).headers["Content-Range"], "bytes 0-99/*")

    def test_pages_load_the_shared_media_helper_before_the_ones_that_need_it(self):
        from pathlib import Path

        pages = Path(__file__).resolve().parents[1] / "reckon_sales_agent" / "reckon_sales_agent" / "page"
        for name in ("video_studio", "media_studio", "approval_inbox"):
            js = (pages / name / f"{name}.js").read_text(encoding="utf-8")
            start = js.index("frappe.require(")
            first = js[start:js.index("() => frappe.require(", start)]
            self.assertIn("rsa_media.js", first, name)
            self.assertNotIn("rsa_video.js", first, name)

    def test_waiting_failed_blocked_and_drive_sentences_are_plain(self):
        self.assertEqual(pb.empty_message("video", "generating"), "This video is still being made.")
        self.assertIn("could not be made", pb.empty_message("image", "failed"))
        self.assertIn("on hold", pb.empty_message("image", "blocked"))
        self.assertIn("cancelled", pb.empty_message("audio", "cancelled"))
        self.assertIn("not connected", pb.drive_message(False))
        self.assertIsNone(pb.drive_message(True))
        self.assertIsNone(pb.drive_message(None))

    def test_item_hides_everything_internal(self):
        view = {"name": "A1", "asset_type": "image", "mime_type": "image/png", "filename": "a.png", "revision": 2,
                "drive_file_id": "DRIVEID-SECRET", "slide": 3}
        data = pb.build_item(view, True).as_dict()
        self.assertNotIn("DRIVEID-SECRET", repr(data))
        self.assertEqual((data["asset"], data["kind"], data["slide"], data["state"]), ("A1", "image", 3, "ready"))
        self.assertTrue(pb.build_item({**view, "mime_type": "text/html"}, True).inline is False)
        blocked = pb.build_item(view, True, drive_ok=False)
        self.assertEqual(blocked.state, "missing")
        self.assertFalse(blocked.inline)


class AssetFileRangeTests(unittest.TestCase):
    DATA = bytes(range(100))

    def setUp(self):
        self.svc = FakeMediaService()
        self.svc.add_asset("Acme", "V1", mime="video/mp4", filename="clip.mp4")
        self.svc.add_asset("Acme", "I1", mime="image/png", filename="a.png")
        self.svc.add_asset("Acme", "P1", mime="application/pdf", filename="brief.pdf")
        self.svc.open_asset = lambda c, u, a, r=None: Opened(self.DATA)

    def _get(self, name, rng=None, **kw):
        with api(service=self.svc, roles=USER) as (mod, _, _):
            mod.frappe.request = SimpleNamespace(headers={"Range": rng} if rng else {})
            return mod.asset_file(name, **kw)

    def test_a_video_seek_returns_exactly_the_bytes_asked(self):
        r = self._get("V1", "bytes=10-19")
        self.assertEqual(r.status, 206)
        self.assertEqual(b"".join(r.chunks), self.DATA[10:20])
        self.assertEqual(r.headers["Content-Range"], "bytes 10-19/100")
        self.assertEqual(r.headers["Accept-Ranges"], "bytes")
        self.assertEqual(r.mimetype, "video/mp4")
        self.assertIn("no-store", r.headers["Cache-Control"])

    def test_no_range_sends_everything_and_says_ranges_work(self):
        r = self._get("V1")
        self.assertEqual((r.status, b"".join(r.chunks)), (200, self.DATA))
        self.assertEqual(r.headers["Accept-Ranges"], "bytes")

    def test_a_range_past_the_end_is_refused_politely(self):
        r = self._get("V1", "bytes=500-")
        self.assertEqual(r.status, 416)
        self.assertEqual(r.headers["Content-Range"], "bytes */100")

    def test_a_download_is_never_partial(self):
        r = self._get("V1", "bytes=10-19", download=1)
        self.assertEqual((r.status, b"".join(r.chunks)), (200, self.DATA))
        self.assertTrue(r.headers["Content-Disposition"].startswith("attachment"))

    def test_pictures_ignore_ranges(self):
        r = self._get("I1", "bytes=1-2")
        self.assertEqual((r.status, b"".join(r.chunks)), (200, self.DATA))
        self.assertEqual(r.headers["Accept-Ranges"], "none")

    def test_a_pdf_opens_in_the_viewer_but_html_never_does(self):
        r = self._get("P1")
        self.assertEqual(r.mimetype, "application/pdf")
        self.assertTrue(r.headers["Content-Disposition"].startswith("inline"))
        self.assertNotIn("sandbox", r.headers["Content-Security-Policy"])
        self.svc.add_asset("Acme", "H1", mime="text/html", filename="x.html")
        h = self._get("H1")
        self.assertEqual(h.mimetype, "application/octet-stream")
        self.assertTrue(h.headers["Content-Disposition"].startswith("attachment"))
        self.assertIn("sandbox", h.headers["Content-Security-Policy"])

    def test_another_companys_file_gives_nothing(self):
        self.svc.add_asset("Other", "X1", mime="video/mp4", filename="theirs.mp4")
        with api(service=self.svc, roles=USER) as (mod, _, _):
            mod.frappe.request = SimpleNamespace(headers={"Range": "bytes=0-5"})
            with self.assertRaises(FrappeThrow):
                mod.asset_file("X1")
            self.assertNotIn("open", [c[0] for c in self.svc.calls])


class PlaybackEndpointTests(unittest.TestCase):
    def setUp(self):
        self.svc = FakeMediaService()
        self.svc.add_asset("Acme", "S1", filename="s1.png")
        self.svc.add_asset("Acme", "S2", filename="s2.png")
        self.svc.add_asset("Other", "X1", filename="theirs.png")
        self.svc.jobs["JOB-A"] = ("Acme", {"job_id": "JOB-A", "status": "completed", "slides": [
            {"slide": 2, "asset": "S2"}, {"slide": 1, "asset": "S1"}]})
        self.svc.jobs["JOB-W"] = ("Acme", {"job_id": "JOB-W", "status": "generating"})
        self.svc.jobs["JOB-X"] = ("Other", {"job_id": "JOB-X", "status": "completed", "asset": "X1"})

    def _call(self, fn, owner=None, download=True, drive=True, roles=USER, **kw):
        with api(service=self.svc, roles=roles) as (mod, _, _):
            owners = {j: c for j, (c, _d) in self.svc.jobs.items()}
            with patch.object(mod, "_job_company", lambda dt, name: owners.get(name)), \
                    patch.object(mod, "_can_download", lambda a: download), \
                    patch.object(mod, "_drive_connected", lambda s, c: drive):
                return getattr(mod, fn)(**kw)

    def test_a_carousel_lists_its_slides_in_order(self):
        out = self._call("get_playback", job_id="JOB-A")
        self.assertEqual([i["asset"] for i in out["items"]], ["S1", "S2"])
        self.assertEqual([i["slide"] for i in out["items"]], [1, 2])
        self.assertTrue(all(i["can_download"] for i in out["items"]))
        self.assertNotIn("DRIVEID-SECRET", repr(out))

    def test_download_flag_follows_permission(self):
        out = self._call("get_playback", download=False, job_id="JOB-A")
        self.assertFalse(any(i["can_download"] for i in out["items"]))

    def test_a_job_still_running_says_so_in_plain_words(self):
        out = self._call("get_playback", job_id="JOB-W")
        self.assertEqual(out["items"], [])
        self.assertEqual(out["message"], "This picture is still being made.")

    def test_drive_not_connected_is_explained(self):
        out = self._call("get_playback", drive=False, asset="S1")
        self.assertEqual(out["items"][0]["state"], "missing")
        self.assertIn("not connected", out["items"][0]["message"])
        none = self._call("get_playback", drive=False, job_id="JOB-W")
        self.assertIn("not connected", none["message"])

    def test_another_companys_job_or_item_looks_like_it_does_not_exist(self):
        with self.assertRaises(FrappeThrow):
            self._call("get_playback", job_id="JOB-X")
        with self.assertRaises(FrappeThrow):
            self._call("get_playback", asset="X1")
        with self.assertRaises(FrappeThrow):
            self._call("get_playback", job_id="NOPE")

    def test_a_person_without_the_role_gets_nothing(self):
        with self.assertRaises(FrappeThrow):
            self._call("get_playback", roles={"Guest"}, job_id="JOB-A")
        with self.assertRaises(FrappeThrow):
            self._call("get_playback", roles={"Guest"}, asset="S1")

    def test_a_job_or_item_is_required_and_names_are_checked(self):
        with self.assertRaises(FrappeThrow):
            self._call("get_playback")
        with self.assertRaises(FrappeThrow):
            self._call("get_playback", job_id="a b; drop")


class PlayerPageTests(unittest.TestCase):
    JS = (ROOT / "public" / "js" / "rsa_player.js").read_text(encoding="utf-8")

    def test_whitelisted_as_a_read(self):
        text = (ROOT / "api_v1_media.py").read_text(encoding="utf-8")
        self.assertRegex(text, r'@frappe\.whitelist\(methods=\["GET"\]\)\ndef get_playback')

    def test_the_page_uses_names_not_drive_links(self):
        for banned in ("drive.google", "googleapis", "access_token", "webViewLink", "drive_file_id"):
            self.assertNotIn(banned, self.JS)
        self.assertIn("asset_file", self.JS)

    def test_text_is_escaped_and_players_are_native(self):
        self.assertIn("escape_html", self.JS)
        for tag in ("<video", "<audio", "controls"):
            self.assertIn(tag, self.JS)
        self.assertNotIn("innerHTML", self.JS)

    def test_forms_and_studios_load_it(self):
        self.assertIn("rsa_player.js", (ROOT / "public" / "js" / "rsa_run_log.js").read_text(encoding="utf-8"))
        for page in ("media_studio/media_studio.js", "video_studio/video_studio.js"):
            self.assertIn("rsa_player", (ROOT / "reckon_sales_agent" / "page" / page).read_text(encoding="utf-8"))

    def test_every_new_string_is_translated(self):
        import csv

        have = {r[0] for r in csv.reader(open(ROOT / "translations" / "bn.csv", encoding="utf-8")) if r}
        for s in set(re.findall(r'__\("([^"]+)"', self.JS)):
            self.assertIn(s, have, s)


if __name__ == "__main__":
    unittest.main()


class NotStoredAndFormTests(unittest.TestCase):
    """A file with no Drive copy and no waiting draft says so; the form scripts mount the player on the first refresh."""

    VIEW = {"name": "A1", "asset_type": "image", "mime_type": "image/png", "filename": "a.png", "revision": 1}

    def test_no_file_anywhere_gives_the_plain_sentence(self):
        item = pb.build_item(self.VIEW, True, True, has_file=False)
        self.assertEqual(item.message, "This file is not stored in Drive yet.")
        self.assertFalse(item.inline)
        self.assertEqual(item.state, "missing")

    def test_a_file_that_exists_is_ready_and_drive_off_still_explained(self):
        self.assertEqual(pb.build_item(self.VIEW, True, True, has_file=True).state, "ready")
        self.assertEqual(pb.build_item(self.VIEW, True, True, has_file=None).state, "ready")
        self.assertIn("Google Drive is not connected", pb.build_item(self.VIEW, True, False, has_file=True).message)

    def test_the_endpoint_flags_an_asset_with_no_file(self):
        svc = FakeMediaService()
        svc.add_asset("Acme", "S1", filename="s1.png")
        with api(service=svc, roles=USER) as (mod, _, _):
            with patch.object(mod, "_can_download", lambda a: True), patch.object(mod, "_drive_connected", lambda s, c: True), \
                    patch.object(mod, "_has_file", lambda *a: False):
                out = mod.get_playback(asset="S1")
        self.assertEqual(out["items"][0]["message"], "This file is not stored in Drive yet.")

    def test_has_file_uses_drive_id_then_draft_check(self):
        with api(service=FakeMediaService(), roles=USER) as (mod, _, _):
            self.assertTrue(mod._has_file(object(), "Acme", "A", {"drive_file_id": "d1"}))
            self.assertIsNone(mod._has_file(object(), "Acme", "A", {}))
            svc = SimpleNamespace(draft_available=lambda c, a: False)
            self.assertFalse(mod._has_file(svc, "Acme", "A", {"drive_file_id": ""}))

    def test_form_scripts_mount_the_player_and_pictures_fall_back_to_a_note(self):
        root = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
        log = (root / "public/js/rsa_run_log.js").read_text(encoding="utf-8")
        player = (root / "public/js/rsa_player.js").read_text(encoding="utf-8")
        media = (root / "public/js/rsa_media.js").read_text(encoding="utf-8")
        self.assertIn("player.onForm(frm, type", log)           # the loaded script mounts it, even on the first refresh
        self.assertNotIn("frappe.ui.form.on(", player)            # no late registration that misses the first refresh
        self.assertIn("Picture cannot be shown", player)
        self.assertIn("Picture cannot be shown", media)
        self.assertIn("data-rsa-img", media)
        self.assertIn("data-rsa-img", (root / "reckon_sales_agent/page/media_studio/media_studio.js").read_text(encoding="utf-8"))
