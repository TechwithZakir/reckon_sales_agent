import base64
import json
import logging
import unittest

from reckon_sales_agent.contracts.canva import CanvaSettings
from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.providers.canva import (
    CanvaNeedsReconnect,
    CanvaNotFound,
    CanvaRateLimited,
    HttpCanvaClient,
    check_download_url,
)

TOKEN = "TOKEN-SECRET-123"
PUBLIC = lambda host: ["93.184.216.34"]  # noqa: E731


class Resp:
    def __init__(self, status=200, body=None, headers=None, chunks=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self._chunks, self.closed = chunks if chunks is not None else [], False

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body

    def iter_content(self, chunk_size=0):
        yield from self._chunks

    def close(self):
        self.closed = True


class Http:
    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def client(*responses, **kw):
    http, clock = Http(*responses), Clock()
    return HttpCanvaClient(http, kw.pop("settings", None), sleep=clock.sleep, clock=clock, resolver=kw.pop("resolver", PUBLIC), **kw), http


class UploadTests(unittest.TestCase):
    def test_upload_sends_documented_headers_and_polls_to_success(self):
        c, http = client(Resp(200, {"job": {"id": "j1", "status": "in_progress"}}),
                         Resp(200, {"job": {"id": "j1", "status": "success", "asset": {"id": "A1"}}}))
        self.assertEqual(c.upload_asset(TOKEN, "Spring sale ✓", b"bytes", "image/png"), "A1")
        method, url, kw = http.requests[0]
        self.assertEqual((method, url), ("POST", "https://api.canva.com/rest/v1/asset-uploads"))
        self.assertEqual(kw["headers"]["Authorization"], f"Bearer {TOKEN}")
        self.assertEqual(kw["headers"]["Content-Type"], "application/octet-stream")
        meta = json.loads(kw["headers"]["Asset-Upload-Metadata"])
        self.assertEqual(base64.b64decode(meta["name_base64"]).decode(), "Spring sale ✓")
        self.assertEqual(http.requests[1][:2], ("GET", "https://api.canva.com/rest/v1/asset-uploads/j1"))
        self.assertTrue(all(r[2]["timeout"] and r[2]["allow_redirects"] is False for r in http.requests))

    def test_name_is_cut_to_50_characters(self):
        c, http = client(Resp(200, {"job": {"id": "j", "status": "success", "asset": {"id": "A"}}}))
        c.upload_asset(TOKEN, "x" * 90, b"b", "image/png")
        meta = json.loads(http.requests[0][2]["headers"]["Asset-Upload-Metadata"])
        self.assertEqual(len(base64.b64decode(meta["name_base64"])), 50)

    def test_success_without_asset_id_is_an_error_not_a_guess(self):
        c, _ = client(Resp(200, {"job": {"id": "j", "status": "success"}}))
        with self.assertRaises(ProviderRejected):
            c.upload_asset(TOKEN, "n", b"b", "image/png")

    def test_failed_job_maps_to_plain_message_and_waiting_is_bounded(self):
        c, _ = client(Resp(200, {"job": {"id": "j", "status": "failed", "error": {"code": "file_too_big", "message": "m"}}}))
        with self.assertRaises(ProviderRejected) as ctx:
            c.upload_asset(TOKEN, "n", b"b", "image/png")
        self.assertIn("too large", ctx.exception.message_for_user)
        slow = [Resp(200, {"job": {"id": "j", "status": "in_progress"}}) for _ in range(60)]
        c, http = client(*slow, upload_wait_seconds=10.0)
        with self.assertRaises(Timeout):
            c.upload_asset(TOKEN, "n", b"b", "image/png")
        self.assertLess(len(http.requests), 20)

    def test_too_big_file_is_refused_before_any_call(self):
        c, http = client()
        with self.assertRaises(ValidationFailed):
            c.upload_asset(TOKEN, "n", b"x" * (50 * 1024 * 1024 + 1), "image/png")
        self.assertEqual(http.requests, [])


class DesignAndExportTests(unittest.TestCase):
    def test_create_design_uses_asset_and_cuts_title(self):
        c, http = client(Resp(200, {"design": {"id": "D1", "urls": {"edit_url": "https://www.canva.com/e", "view_url": "v"}}}))
        self.assertEqual(c.create_design(TOKEN, "A1", "t" * 400), ("D1", "https://www.canva.com/e"))
        body = json.loads(http.requests[0][2]["data"])
        self.assertEqual((body["asset_id"], len(body["title"])), ("A1", 255))

    def test_missing_edit_url_is_an_error(self):
        c, _ = client(Resp(200, {"design": {"id": "D1", "urls": {}}}))
        with self.assertRaises(ProviderRejected):
            c.create_design(TOKEN, "A1", "t")

    def test_export_defaults(self):
        ok = {"job": {"id": "E1", "status": "in_progress"}}
        c, http = client(Resp(200, ok), Resp(200, ok), Resp(200, {"design": {"id": "D", "urls": {"edit_url": "u"},
                                                                     "thumbnail": {"width": 100, "height": 200, "url": "t"}}}),
                         Resp(200, ok), Resp(200, {"design": {"id": "D", "urls": {"edit_url": "u"}}}), Resp(200, ok))
        c.start_export(TOKEN, "D", "png")
        c.start_export(TOKEN, "D", "jpg")
        c.start_export(TOKEN, "D", "mp4")
        c.start_export(TOKEN, "D", "mp4")
        bodies = [json.loads(r[2]["data"])["format"] for r in http.requests if r[0] == "POST"]
        self.assertEqual(bodies[0], {"type": "png", "lossless": True})
        self.assertEqual(bodies[1], {"type": "jpg", "quality": 90})
        self.assertEqual(bodies[2], {"type": "mp4", "quality": "vertical_1080p"})
        self.assertEqual(bodies[3], {"type": "mp4", "quality": "horizontal_1080p"})      # unknown shape: horizontal

    def test_export_statuses_and_error_codes(self):
        c, _ = client(Resp(200, {"job": {"id": "E", "status": "in_progress"}}),
                      Resp(200, {"job": {"id": "E", "status": "success", "urls": ["https://x.canva.com/a.png"]}}),
                      Resp(200, {"job": {"id": "E", "status": "failed", "error": {"code": "license_required", "message": "m"}}}),
                      Resp(200, {"job": {"id": "E", "status": "failed", "error": {"code": "approval_required"}}}),
                      Resp(200, {"job": {"id": "E", "status": "failed", "error": {"code": "internal_failure"}}}),
                      Resp(200, {"job": {"id": "E", "status": "success"}}))
        self.assertEqual(c.get_export(TOKEN, "E")["status"], "in_progress")
        self.assertEqual(c.get_export(TOKEN, "E")["urls"], ["https://x.canva.com/a.png"])
        self.assertIn("licence", c.get_export(TOKEN, "E")["message"])
        self.assertIn("approve", c.get_export(TOKEN, "E")["message"])
        self.assertIn("try again", c.get_export(TOKEN, "E")["message"])
        with self.assertRaises(ProviderRejected):
            c.get_export(TOKEN, "E")                       # success without urls

    def test_ids_in_paths_are_validated(self):
        c, http = client()
        with self.assertRaises(ValidationFailed):
            c.get_design(TOKEN, "../../oauth/token")
        self.assertEqual(http.requests, [])


class ErrorMappingTests(unittest.TestCase):
    def test_429_maps_to_retryable_with_retry_after(self):
        c, _ = client(Resp(429, {"code": "too_many_requests"}, {"Retry-After": "17"}))
        with self.assertRaises(CanvaRateLimited) as ctx:
            c.get_design(TOKEN, "D")
        self.assertEqual(ctx.exception.retry_after, 17.0)
        self.assertIsInstance(ctx.exception, ProviderUnavailable)

    def test_401_not_found_and_5xx_and_network(self):
        c, _ = client(Resp(401, {"code": "invalid_access_token"}), Resp(404, {"code": "design_not_found"}),
                      Resp(503), ConnectionError("boom https://x?sig=secret"), TimeoutError())
        with self.assertRaises(CanvaNeedsReconnect):
            c.get_design(TOKEN, "D")
        with self.assertRaises(CanvaNotFound):
            c.get_design(TOKEN, "D")
        with self.assertRaises(ProviderUnavailable):
            c.get_design(TOKEN, "D")
        with self.assertRaises(ProviderUnavailable) as ctx:
            c.get_design(TOKEN, "D")
        self.assertNotIn("secret", ctx.exception.detail + str(ctx.exception))
        with self.assertRaises(Timeout):
            c.get_design(TOKEN, "D")

    def test_token_is_never_logged_or_in_errors(self):
        c, _ = client(Resp(500, {"code": "x", "message": TOKEN}), Resp(200, [1]))
        with self.assertLogs(level="DEBUG") as logs:
            logging.getLogger().debug("probe")
            for _ in range(2):
                try:
                    c.get_design(TOKEN, "D")
                except Exception as exc:  # noqa: BLE001
                    self.assertNotIn(TOKEN, f"{exc} {getattr(exc, 'detail', '')}")
        self.assertNotIn(TOKEN, "\n".join(logs.output))


class DownloadGuardTests(unittest.TestCase):
    def test_url_rules(self):
        good = "https://export-download.canva.com/abc/file.png?sig=1"
        self.assertEqual(check_download_url(good, resolver=PUBLIC), good)
        for bad in ("http://export-download.canva.com/a", "https://evil.example.com/a", "https://canva.com.evil.com/a",
                    "https://127.0.0.1/a", "https://[::1]/a", "https://user:pw@x.canva.com/a", "https://x.canva.com:8443/a",
                    "ftp://x.canva.com/a", "https://169.254.169.254/latest", "", "not a url"):
            with self.assertRaises(ValidationFailed, msg=bad):
                check_download_url(bad, resolver=PUBLIC)

    def test_private_resolution_is_refused(self):
        for address in ("10.0.0.5", "127.0.0.1", "169.254.169.254", "192.168.1.1", "::1", "fd00::1"):
            with self.assertRaises(ValidationFailed, msg=address):
                check_download_url("https://x.canva.com/a", resolver=lambda h, a=address: [a])
        with self.assertRaises(ValidationFailed):
            check_download_url("https://x.canva.com/a", resolver=lambda h: ["93.184.216.34", "10.0.0.1"])

    def test_extra_host_from_config(self):
        self.assertTrue(check_download_url("https://files.example-cdn.net/a", ("example-cdn.net",), PUBLIC))

    def test_download_returns_bytes_and_sends_no_credentials(self):
        c, http = client(Resp(200, headers={"Content-Type": "image/png; charset=x", "Content-Length": "6"}, chunks=[b"abc", b"def"]))
        self.assertEqual(c.download("https://x.canva.com/a.png"), (b"abcdef", "image/png"))
        self.assertNotIn("Authorization", http.requests[0][2].get("headers", {}))

    def test_redirect_off_allowed_hosts_is_refused(self):
        for target in ("https://evil.example.com/x", "http://x.canva.com/x", "https://169.254.169.254/x"):
            c, http = client(Resp(302, headers={"Location": target}))
            with self.assertRaises(ValidationFailed, msg=target):
                c.download("https://x.canva.com/a.png")
            self.assertEqual(len(http.requests), 1)

    def test_redirect_inside_canva_is_followed_but_bounded(self):
        c, _ = client(Resp(302, headers={"Location": "https://y.canva.com/b"}), Resp(200, chunks=[b"ok"]))
        self.assertEqual(c.download("https://x.canva.com/a")[0], b"ok")
        c, _ = client(*[Resp(302, headers={"Location": "https://y.canva.com/b"}) for _ in range(6)])
        with self.assertRaises(ValidationFailed):
            c.download("https://x.canva.com/a")

    def test_size_cap_by_header_and_by_stream(self):
        small = CanvaSettings(max_download_bytes=10)
        c, _ = client(Resp(200, headers={"Content-Length": "11"}, chunks=[b"x" * 11]), settings=small)
        with self.assertRaises(ValidationFailed):
            c.download("https://x.canva.com/a")
        c, _ = client(Resp(200, headers={}, chunks=[b"x" * 6, b"x" * 6]), settings=small)       # no header: stream count
        with self.assertRaises(ValidationFailed):
            c.download("https://x.canva.com/a")


if __name__ == "__main__":
    unittest.main()
