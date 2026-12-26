"""17.3 SSRF: every outbound fetch path (blueprint 15.3, 15.4).

Two layers:
* the real guards (``research.url_safety`` for web pages and customer URLs, ``providers.canva.check_download_url`` for
  Canva downloads) are exercised with hostile addresses, including the numeric forms a resolver turns into loopback;
* an AST inventory of every module that makes an outbound HTTP call. A new module is a test failure until someone has
  decided whether its URL can be influenced by a customer or by a web page, and listed it below.
"""
import ast
import unittest

from s6_support import APP, parse, python_files, rel

from reckon_sales_agent.contracts import ValidationFailed
from reckon_sales_agent.providers import canva
from reckon_sales_agent.research import url_safety as us

HTTP_CALLS = {"requests.get", "requests.post", "requests.put", "requests.delete", "requests.request", "requests.head",
              "session.get", "session.post", "http.request", "urlopen", "urllib.request.urlopen", "pool.urlopen"}

# Modules whose outbound URL is a fixed vendor host (or a vendor-configured base URL), never taken from a customer
# or from page content. Reviewed 2026-12-13; docs/security/ssrf.md lists the reason for each.
FIXED_HOST = {
    "providers/tts_google.py", "providers/video_google.py", "providers/social/http.py",   # fixed vendor hosts only (social channel adapters)
    "agents/chat.py", "agents/deliverability.py", "agents/social.py", "agents/social_connect.py",
    "connectors/apify_maps.py", "connectors/google_places.py", "connectors/places_lookup.py", "connectors/scrapingbee_maps.py",
    "connectors/scrapingdog_maps.py", "connectors/search_api.py", "connectors/serpapi_maps.py",
    "leads_bridge.py", "providers/brevo.py", "providers/llm.py", "providers/sms.py", "providers/twilio.py",
    "providers/whatchimp.py", "research/website_finder.py", "telephony.py", "storage/drive_client.py",
    "providers/embeddings.py",   # embeddings: the AI provider base URL already chosen and checked by providers/factory.get_llm
    "providers/channels.py",   # Conversations: graph.facebook.com and the WhatsApp/Telegram vendor hosts only
    "providers/captcha.py",   # website chat human check: one POST to the fixed Cloudflare Turnstile siteverify address
    "providers/telegram.py",   # Telegram Bot API: the fixed host api.telegram.org only
    "providers/whatsapp_signup.py",   # Meta Embedded Signup: the fixed host graph.facebook.com only (default_transport refuses others)
    "agents/voice.py", "providers/routing.py",   # routing: a counting Session wrapper, no URL of its own
    "leadimport/sheets.py",   # Google Sheets import: https docs.google.com / *.google.com only, redirects checked by hand
}
# Modules that fetch a URL a customer typed or a page contained: each must validate it with url_safety first.
CUSTOMER_URL = {"api_channels.py": "validate_url", "automation/engine.py": "validate_url",
                "campaigns/webhook_service.py": "validate_url", "agents/voice.py": "validate_url",
                "conversations/assistant/hear.py": "validate_url",   # a voice note's address from Meta's webhook
                "campaigns/verify_service.py": None, "campaigns/tracking.py": None, "providers/canva.py": "check_download_url",
                "research/url_safety.py": "validate_url",
                "conversations/channels/api.py": "validate_url"}   # API channel: the customer's reply web address


def outbound_modules():
    found = {}
    for path in python_files():
        text = path.read_text(encoding="utf-8")
        tree = parse(path)
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) in HTTP_CALLS]
        uses_http = any(isinstance(n, (ast.Import, ast.ImportFrom)) and any(
            (a.name if isinstance(n, ast.Import) else n.module or "").split(".")[0] in {"requests", "urllib3", "httpx"}
            for a in n.names + ([ast.alias(name=n.module or "")] if isinstance(n, ast.ImportFrom) else []))
            for n in ast.walk(tree))
        if calls or (uses_http and ("requests." in text or "urllib3." in text)):
            found[rel(path)] = calls
    return found


class InventoryTests(unittest.TestCase):
    def test_every_module_that_calls_out_is_reviewed(self):
        modules = set(outbound_modules())
        reviewed = FIXED_HOST | set(CUSTOMER_URL)
        self.assertEqual(modules - reviewed, set(),
                         "New outbound HTTP code: decide if a customer or page can choose the URL, then list it in "
                         "FIXED_HOST or CUSTOMER_URL (and use url_safety for the latter).")

    def test_customer_url_modules_validate_before_fetching_and_refuse_redirects(self):
        for module, guard in CUSTOMER_URL.items():
            if not guard or module in ("research/url_safety.py", "providers/canva.py"):
                continue
            tree = parse(APP / module)
            text = (APP / module).read_text(encoding="utf-8")
            self.assertIn(guard, text, module)
            for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) in HTTP_CALLS
                         and n.args and isinstance(n.args[0], ast.Name)):       # a variable URL: the customer's
                kws = {k.arg: ast.unparse(k.value) for k in call.keywords}
                self.assertEqual(kws.get("allow_redirects"), "False", f"{module}:{call.lineno} follows redirects")
                self.assertIn("timeout", kws, f"{module}:{call.lineno} has no timeout")

    def test_every_outbound_call_has_a_timeout(self):
        bad = []
        for module, calls in outbound_modules().items():
            for call in calls:
                if ast.unparse(call.func) == "pool.urlopen":
                    continue                                    # the pool carries the timeout (url_safety._pool)
                if not any(k.arg == "timeout" for k in call.keywords) and not any(k.arg is None for k in call.keywords):
                    bad.append(f"{module}:{call.lineno}")
        self.assertEqual(bad, [])

    def test_image_video_provider_adapters_never_fetch_urls_themselves(self):
        # A provider answer that contains a URL must not be fetched by the adapter (SSRF through a hostile vendor
        # response). Adapters use their SDK; any download goes through a guarded helper added with its own entry above.
        for path in python_files():
            r = rel(path)
            if r.startswith(("providers/media/", "media/video/")) or r in ("providers/video_fake.py", "providers/video_factory.py",
                                                                           "providers/tts_openai.py", "providers/stt_openai.py"):
                text = path.read_text(encoding="utf-8")
                for needle in ("requests.", "urlopen", "urllib.request", "httpx.", "urllib3."):
                    self.assertNotIn(needle, text, f"{r} fetches by itself ({needle})")


class PageFetchGuardTests(unittest.TestCase):
    """The real ``validate_url`` with the real resolver for names that need no network, and a fake for the rest."""

    def refused(self, url, resolver=None):
        with self.assertRaises(us.UnsafeURL, msg=url):
            us.validate_url(url, resolver) if resolver else us.validate_url(url)

    def test_loopback_private_metadata_and_reserved_literals_are_refused(self):
        for url in ("http://127.0.0.1/", "http://127.1/", "http://0.0.0.0/", "http://10.0.0.5/", "http://172.16.3.4/",
                    "http://192.168.1.1/", "http://169.254.169.254/latest/meta-data/", "http://100.64.0.1/",
                    "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://[fe80::1]/", "http://[fd00:ec2::254]/",
                    "http://224.0.0.1/", "http://255.255.255.255/"):
            self.refused(url)

    def test_numeric_encodings_that_resolve_to_loopback_are_refused(self):
        for url in ("http://2130706433/", "http://0x7f000001/", "http://0177.0.0.1/", "http://0x7f.0.0.1/"):
            self.refused(url)

    def test_names_that_point_inside_are_refused(self):
        for url in ("http://localhost/", "http://LOCALHOST./", "http://metadata.google.internal/", "http://printer.local/",
                    "http://x.internal/", "http://a.localhost/"):
            self.refused(url)

    def test_scheme_credentials_and_port_tricks_are_refused(self):
        for url in ("file:///etc/passwd", "gopher://example.com/", "ftp://example.com/", "javascript:alert(1)",
                    "http://user:pw@example.com/", "http://example.com:22/", "http://example.com:6379/",
                    "http://example.com:99999/", "", "http://", "//example.com"):
            self.refused(url, lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 80))])

    def test_a_host_with_any_private_address_is_refused_rebinding_style(self):
        mixed = lambda host, port, proto=0: [(0, 0, 0, "", ("93.184.216.34", port)), (0, 0, 0, "", ("10.0.0.1", port))]  # noqa: E731
        self.refused("http://rebind.example.com/", mixed)

    def test_a_public_host_is_accepted_and_pinned_to_the_checked_address(self):
        public = lambda host, port, proto=0: [(0, 0, 0, "", ("93.184.216.34", port))]  # noqa: E731
        self.assertEqual(us.validate_url("https://example.com/a", public), ("https", "example.com", 443, "93.184.216.34"))

    def test_a_redirect_to_an_internal_address_is_refused_on_the_second_hop(self):
        public = lambda host, port, proto=0: [(0, 0, 0, "", ("93.184.216.34" if host == "example.com" else "10.0.0.9", port))]  # noqa: E731

        class Resp:
            status, headers = 302, {"Location": "http://internal.example.net/admin"}

            def release_conn(self):
                pass

        class Pool:
            def urlopen(self, *a, **k):
                return Resp()

        with self.assertRaises(us.UnsafeURL):
            us.fetch("https://example.com/", user_agent="t", resolver=public, pool_factory=lambda *a: Pool())

    def test_a_redirect_loop_and_a_huge_page_are_bounded(self):
        public = lambda host, port, proto=0: [(0, 0, 0, "", ("93.184.216.34", port))]  # noqa: E731

        class Loop:
            status, headers = 302, {"Location": "/again"}

            def release_conn(self):
                pass

        class LoopPool:
            def urlopen(self, *a, **k):
                return Loop()

        with self.assertRaises(us.FetchError):
            us.fetch("https://example.com/", user_agent="t", resolver=public, pool_factory=lambda *a: LoopPool(), max_redirects=3)

        class Big:
            status, headers = 200, {"Content-Type": "text/html"}

            def release_conn(self):
                pass

            def stream(self, n):
                for _ in range(100):
                    yield b"x" * 100_000

            def read(self, n=-1):
                return b"x" * min(n if n > 0 else 100_000, 100_000)

        class BigPool:
            def urlopen(self, *a, **k):
                return Big()

        try:
            result = us.fetch("https://example.com/", user_agent="t", resolver=public, pool_factory=lambda *a: BigPool(), max_bytes=50_000)
            self.assertLessEqual(len(result.text), 60_000)
            self.assertTrue(result.truncated)
        except us.FetchError:
            pass  # refusing an oversized page is also a safe outcome


class CanvaDownloadGuardTests(unittest.TestCase):
    public = staticmethod(lambda host: ["93.184.216.34"])

    def refused(self, url, resolver=None):
        with self.assertRaises(ValidationFailed, msg=url):
            canva.check_download_url(url, resolver=resolver or self.public)

    def test_only_https_canva_hosts_without_credentials_or_odd_ports(self):
        for url in ("http://export-download.canva.com/x.png", "https://export-download.canva.com.evil.com/x.png",
                    "https://evilcanva.com/x.png", "https://evil.com/?u=export-download.canva.com",
                    "https://user:pw@export-download.canva.com/x", "https://export-download.canva.com:8443/x",
                    "https://127.0.0.1/x.png", "https://[::1]/x.png", "file:///etc/passwd", "https://canva.com@evil.com/x"):
            self.refused(url)

    def test_a_canva_name_that_resolves_to_a_private_address_is_refused(self):
        self.refused("https://export-download.canva.com/x.png", lambda host: ["10.0.0.7"])
        self.refused("https://export-download.canva.com/x.png", lambda host: ["93.184.216.34", "127.0.0.1"])
        self.refused("https://export-download.canva.com/x.png", lambda host: [])

    def test_a_real_canva_download_host_passes(self):
        url = "https://export-download.canva.com/abc/design.png?sig=1"
        self.assertEqual(canva.check_download_url(url, resolver=self.public), url)

    def test_the_client_download_checks_every_redirect_hop(self):
        # Real client code path with a scripted HTTP stand-in: a redirect from a Canva host to an internal one.
        calls = []

        class Resp:
            def __init__(self, status, location=""):
                self.status_code, self.headers = status, {"Location": location} if location else {}

            def close(self):
                pass

            def iter_content(self, chunk_size=0):
                yield b"x"

        class Http:
            def request(self, method, url, **kw):
                calls.append(url)
                return Resp(302, "http://169.254.169.254/latest/meta-data/")

        client = _client_with(Http())
        with self.assertRaises(ValidationFailed):
            client.download("https://export-download.canva.com/x.png")
        self.assertEqual(len(calls), 1, "the internal address must never be requested")


def _client_with(http):
    """A real HttpCanvaClient wired to a scripted ``http`` and a fake resolver. Skips if its constructor changes."""
    import inspect

    cls = next(c for n, c in vars(canva).items() if inspect.isclass(c) and hasattr(c, "download") and c.__module__ == canva.__name__)
    params = inspect.signature(cls.__init__).parameters
    kwargs = {}
    for name, value in (("http", http), ("resolver", lambda host: ["93.184.216.34"]), ("extra_hosts", ()),
                        ("sleep", lambda s: None)):
        if name in params:
            kwargs[name] = value
    if "settings" in params:
        kwargs["settings"] = canva.CanvaSettings() if hasattr(canva, "CanvaSettings") else None
    if "token_provider" in params:
        kwargs["token_provider"] = lambda: "T"
    return cls(**kwargs)


if __name__ == "__main__":
    unittest.main()
