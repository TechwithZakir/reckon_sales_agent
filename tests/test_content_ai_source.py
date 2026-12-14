"""The repurposer's page fetch: public pages only, with size and time caps (no network; fake resolver and connection)."""
import time
import unittest

from reckon_sales_agent.content_studio.ai import source
from reckon_sales_agent.content_studio.ai.types import BadRequest
from reckon_sales_agent.research import url_safety as us

PUBLIC = lambda host, port, proto=0: [(0, 0, 0, "", ("93.184.216.34", port))]  # noqa: E731
PAGE = b"<html><head><title>Big news</title></head><body><script>steal()</script><p>" + b"We opened a shop in Uttara today. " * 5 + b"</p></body></html>"


class Resp:
    def __init__(self, status=200, headers=None, body=PAGE, delay=0.0):
        self.status, self.headers, self.body, self.delay, self.pos = status, headers or {"Content-Type": "text/html"}, body, delay, 0

    def release_conn(self):
        pass

    def read(self, n=-1):
        time.sleep(self.delay)
        chunk = self.body[self.pos:self.pos + (n if n > 0 else len(self.body))]
        self.pos += len(chunk)
        return chunk


def fetcher(responses, resolver=PUBLIC, seen=None, **override):
    """The real ``url_safety.fetch`` with a fake resolver and a fake connection that serves ``responses`` in order."""
    queue = list(responses)

    class Pool:
        def urlopen(self, method, path, **kw):
            if seen is not None:
                seen.append((method, path))
            return queue.pop(0) if len(queue) > 1 else queue[0]

    def call(url, **kw):
        return us.fetch(url, resolver=resolver, pool_factory=lambda *a: Pool(), **{**kw, **override})

    return call


class RefusedAddressTests(unittest.TestCase):
    def refused(self, url, resolver=PUBLIC):
        seen = []
        with self.assertRaises(BadRequest, msg=url) as caught:
            source.fetch_page_text(url, fetcher([Resp()], resolver, seen))
        self.assertEqual(seen, [], f"{url} must be refused before any connection")
        text = str(caught.exception)
        self.assertNotIn("127.0.0.1", text)
        self.assertNotIn("Traceback", text)

    def test_loopback_private_link_local_and_metadata(self):
        for url in ("http://127.0.0.1/", "http://localhost/", "http://10.1.2.3/", "http://192.168.0.5/", "http://172.16.0.1/",
                    "http://169.254.169.254/latest/meta-data/", "http://[::1]/", "http://[fe80::1]/", "http://metadata.google.internal/",
                    "http://100.64.0.1/", "http://printer.local/"):
            self.refused(url)

    def test_numeric_encodings_of_loopback_are_refused_with_the_real_resolver(self):
        import socket

        for url in ("http://2130706433/", "http://0x7f000001/", "http://0177.0.0.1/", "http://127.1/"):
            self.refused(url, socket.getaddrinfo)

    def test_a_name_that_resolves_inside_is_refused(self):
        self.refused("http://innocent.example.com/", lambda h, p, proto=0: [(0, 0, 0, "", ("10.0.0.9", p))])

    def test_non_http_schemes_credentials_and_odd_ports(self):
        for url in ("file:///etc/passwd", "ftp://example.com/x", "gopher://example.com/", "javascript:alert(1)",
                    "http://user:pw@example.com/", "http://example.com:22/", "http://example.com:6379/"):
            self.refused(url)

    def test_empty_and_overlong_addresses(self):
        for url in ("", "   ", "http://example.com/" + "a" * 2100):
            with self.assertRaises(BadRequest):
                source.fetch_page_text(url, fetcher([Resp()]))

    def test_redirect_to_a_private_address_is_refused_on_the_hop(self):
        resolver = lambda h, p, proto=0: [(0, 0, 0, "", ("93.184.216.34" if h == "example.com" else "10.0.0.9", p))]  # noqa: E731
        seen = []
        redirect = Resp(302, {"Location": "http://intranet.example.net/admin"})
        with self.assertRaises(BadRequest):
            source.fetch_page_text("https://example.com/", fetcher([redirect], resolver, seen))
        self.assertEqual(len(seen), 1)                   # only the first, public hop was ever requested

    def test_redirect_to_metadata_and_to_a_file_url_is_refused(self):
        for target in ("http://169.254.169.254/latest/", "file:///etc/passwd"):
            with self.assertRaises(BadRequest):
                source.fetch_page_text("https://example.com/", fetcher([Resp(302, {"Location": target})]))

    def test_redirect_loops_are_bounded(self):
        with self.assertRaises(BadRequest):
            source.fetch_page_text("https://example.com/", fetcher([Resp(302, {"Location": "/again"})]))


class CapsAndParsingTests(unittest.TestCase):
    def test_a_public_page_becomes_plain_text_without_scripts(self):
        title, text = source.fetch_page_text("https://example.com/news", fetcher([Resp()]))
        self.assertEqual(title, "Big news")
        self.assertIn("opened a shop in Uttara", text)
        self.assertNotIn("steal()", text)

    def test_a_scheme_less_address_gets_https(self):
        seen = []
        source.fetch_page_text("example.com/news", fetcher([Resp()], seen=seen))
        self.assertEqual(seen[0][1], "/news")

    def test_a_huge_page_is_cut_at_the_size_cap(self):
        big = b"<p>" + b"word " * 400_000 + b"</p>"
        title, text = source.fetch_page_text("https://example.com/", fetcher([Resp(body=big)]))
        self.assertLessEqual(len(text), source.MAX_CHARS)
        self.assertEqual(source.MAX_BYTES, 600_000)      # the cap passed to the fetcher

    def test_the_tighter_caps_are_the_ones_passed_down(self):
        got = {}

        def spy(url, **kw):
            got.update(kw)
            raise us.FetchError("x")

        with self.assertRaises(BadRequest):
            source.fetch_page_text("https://example.com/", spy)
        self.assertEqual((got["timeout"], got["max_bytes"], got["max_redirects"]), (source.TIMEOUT, source.MAX_BYTES, source.MAX_REDIRECTS))

    def test_a_slow_server_times_out(self):
        slow = Resp(delay=0.3, body=b"<p>" + b"slow " * 5000 + b"</p>")
        with self.assertRaises(BadRequest) as caught:
            source.fetch_page_text("https://example.com/", fetcher([slow], timeout=0.1))
        self.assertIn("could not be read", str(caught.exception))

    def test_not_a_web_page_and_http_errors_are_plain(self):
        for resp in (Resp(headers={"Content-Type": "application/pdf"}), Resp(404), Resp(500)):
            with self.assertRaises(BadRequest) as caught:
                source.fetch_page_text("https://example.com/", fetcher([resp]))
            self.assertNotIn("HTTP", str(caught.exception))

    def test_a_page_with_almost_no_text_is_refused(self):
        with self.assertRaises(BadRequest):
            source.fetch_page_text("https://example.com/", fetcher([Resp(body=b"<html><body>hi</body></html>")]))


if __name__ == "__main__":
    unittest.main()
