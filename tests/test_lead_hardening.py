"""Lead agent hardening: polite crawling, shared extractor, country-aware phones (no bench needed)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from bs4 import BeautifulSoup  # noqa: E402

from reckon_sales_agent.connectors.base import DiscoveryQuery  # noqa: E402
from reckon_sales_agent.connectors.directory_crawler import DirectoryCrawler  # noqa: E402
from reckon_sales_agent.discovery.normalize import (  # noqa: E402
    calling_code,
    email_status,
    normalize_phone,
    phone_status,
)
from reckon_sales_agent.research.crawl import crawl_site  # noqa: E402
from reckon_sales_agent.research.extract import normalize_social, rank_emails, whatsapp_number  # noqa: E402
from reckon_sales_agent.research.parser import parse_html  # noqa: E402
from reckon_sales_agent.research.politeness import Politeness, ResponseCache  # noqa: E402
from reckon_sales_agent.research.url_safety import FetchError, FetchResult, polite_user_agent  # noqa: E402

HOME = '<html><body><a href="/contact">Contact</a><a href="/about">About</a>Welcome</body></html>'


def fake_fetcher(pages, calls, robots=None, robots_error=None):
    def fetch(url, **kwargs):
        calls.append(url)
        if url.endswith("/robots.txt"):
            if robots_error:
                raise robots_error
            if robots is None:
                raise FetchError("HTTP 404", status=404)
            return FetchResult(url, 200, "text/plain", robots, False)
        if url not in pages:
            raise FetchError("HTTP 404", status=404)
        return FetchResult(url, 200, "text/html", pages[url], False)
    return fetch


class Clock:
    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class RobotsTests(unittest.TestCase):
    def crawl(self, robots=None, robots_error=None, cache=None):
        calls, clock = [], Clock()
        pages = {"https://a.example/": HOME, "https://a.example/contact": "<p>call 01711-123456</p>",
                 "https://a.example/about": "<p>about</p>"}
        fetcher = fake_fetcher(pages, calls, robots, robots_error)
        politeness = Politeness("Bot/1.0", fetcher=fetcher, sleep=clock.sleep, clock=clock.time)
        result = crawl_site("https://a.example/", politeness=politeness, max_pages=4, fetcher=fetcher,
                            cache=cache, user_agent="Bot/1.0")
        return result, calls, clock

    def test_each_page_is_checked_not_only_the_home_page(self):
        result, calls, _ = self.crawl(robots="User-agent: *\nDisallow: /contact\n")
        self.assertEqual([p.url for p in result.pages], ["https://a.example/", "https://a.example/about"])
        self.assertNotIn("https://a.example/contact", calls)
        self.assertTrue(any("/contact" in e and "robots" in e for e in result.errors))
        self.assertEqual(calls.count("https://a.example/robots.txt"), 1)  # read once per site

    def test_missing_robots_file_means_no_rules(self):
        result, _, _ = self.crawl(robots=None)
        self.assertEqual(len(result.pages), 3)

    def test_server_error_or_timeout_on_robots_fails_closed(self):
        for error in (FetchError("HTTP 503", status=503), FetchError("Timed out", transient=True),
                      FetchError("Connection failed: ConnectTimeoutError", transient=True)):
            result, calls, _ = self.crawl(robots_error=error)
            self.assertEqual(result.home_state, "unavailable", error)
            self.assertEqual(result.pages, [])
            self.assertEqual(calls, ["https://a.example/robots.txt"])

    def test_forbidden_robots_file_is_treated_as_no_rules(self):
        result, _, _ = self.crawl(robots_error=FetchError("HTTP 403", status=403))
        self.assertEqual(len(result.pages), 3)

    def test_disallowed_home_stops_everything(self):
        result, calls, _ = self.crawl(robots="User-agent: *\nDisallow: /\n")
        self.assertEqual(result.home_state, "disallowed")
        self.assertEqual(calls, ["https://a.example/robots.txt"])

    def test_pauses_between_pages_and_honours_crawl_delay(self):
        _, _, clock = self.crawl(robots="User-agent: *\nCrawl-delay: 5\n")
        self.assertEqual(len(clock.sleeps), 2)
        self.assertTrue(all(abs(s - 5) < 1e-6 for s in clock.sleeps))
        _, _, clock = self.crawl(robots=None)
        self.assertTrue(all(abs(s - 1.0) < 1e-6 for s in clock.sleeps))

    def test_cache_skips_the_network_and_the_pause(self):
        store = {}

        class Store:
            def get(self, key):
                return store.get(key)

            def set(self, key, value, ttl):
                store[key] = value

        cache = ResponseCache(Store(), 60)
        self.crawl(cache=cache)
        _, calls, clock = self.crawl(cache=cache)
        self.assertEqual([c for c in calls if not c.endswith("robots.txt")], [])
        self.assertEqual(clock.sleeps, [])

    def test_stops_when_the_caller_says_the_allowance_is_used_up(self):
        calls, clock = [], Clock()
        fetcher = fake_fetcher({"https://a.example/": HOME}, calls)
        politeness = Politeness("Bot/1.0", fetcher=fetcher, sleep=clock.sleep, clock=clock.time)
        result = crawl_site("https://a.example/", politeness=politeness, fetcher=fetcher, user_agent="Bot/1.0",
                            may_fetch=lambda: "Monthly research limit reached.")
        self.assertEqual(result.pages, [])
        self.assertIn("Monthly research limit reached.", result.errors)

    def test_user_agent_carries_a_contact_url_only_when_it_is_public(self):
        self.assertEqual(polite_user_agent("Bot/1.0", "https://reckon.example/crawler"),
                         "Bot/1.0 (+https://reckon.example/crawler)")
        for bad in ("", "http://localhost:8000", "http://127.0.0.1/", "https://bench.local/", "ftp://x.example"):
            self.assertEqual(polite_user_agent("Bot/1.0", bad), "Bot/1.0", bad)
        self.assertEqual(polite_user_agent("Bot/1.0 (+https://me.example)", "https://reckon.example"),
                         "Bot/1.0 (+https://me.example)")

    def test_directory_crawler_fails_closed_too(self):
        calls = []
        fetcher = fake_fetcher({"https://dir.example/m": "<a href='https://x.example/'>Xyz Traders</a>"}, calls,
                               robots_error=FetchError("HTTP 500", status=500))
        crawler = DirectoryCrawler(["https://dir.example/m"], user_agent="t", fetcher=fetcher, sleep=lambda s: None)
        self.assertEqual(list(crawler.discover(DiscoveryQuery("x", "Dhaka", "x", 5))), [])
        self.assertNotIn("https://dir.example/m", calls)


class ExtractorTests(unittest.TestCase):
    PAGE = """<html><head><script type="application/ld+json">
      {"@context":"https://schema.org","@type":"LocalBusiness","name":"Lazz Pharma","telephone":"+880 1711-000111",
       "email":"mailto:hello@lazz.example","sameAs":["https://www.facebook.com/lazzpharma?ref=x","https://lazz.example"],
       "contactPoint":{"@type":"ContactPoint","telephone":"02-5551234","email":"sales@lazz.example"}}
      </script></head><body>
      <a href="tel:+8801811222333">call</a><a href="https://wa.me/8801911444555?text=hi">WhatsApp</a>
      <a href="mailto:noreply@lazz.example">x</a><a href="mailto:jane.doe@gmail.com">x</a>
      <a href="https://www.facebook.com/sharer/sharer.php?u=1">share</a>
      <p>Email info@lazz.example or 01711-000111</p></body></html>"""

    def test_json_ld_tel_wa_me_and_text_are_merged_and_ranked(self):
        page = parse_html(self.PAGE, "https://www.lazz.example/")
        self.assertEqual(page.organisation, "Lazz Pharma")
        self.assertEqual(page.emails, ["sales@lazz.example", "hello@lazz.example", "info@lazz.example",
                                       "jane.doe@gmail.com"])  # no-reply dropped, free mailbox last
        self.assertEqual(page.phones[0], "+8801711000111")
        self.assertIn("+8801811222333", page.phones)
        self.assertIn("+8801911444555", page.phones)
        self.assertEqual(page.whatsapp, ["+8801911444555"])
        self.assertEqual(len(set(page.phones)), len(page.phones))
        self.assertEqual(page.social_profiles, ["https://www.facebook.com/lazzpharma"])

    def test_directory_crawler_uses_the_same_extractor(self):
        html = '<script type="application/ld+json">' + self.PAGE.split('type="application/ld+json">')[1].split("</script>")[0] + "</script>"
        from reckon_sales_agent.connectors.directory_crawler import extract_businesses
        found = extract_businesses(BeautifulSoup(html, "html.parser"), "https://dir.example/")
        self.assertEqual(found[0]["business_name"], "Lazz Pharma")
        self.assertEqual(found[0]["email"], "sales@lazz.example")
        self.assertEqual(found[0]["phone"], "+880 1711-000111")

    def test_social_links_are_normalised_per_network(self):
        cases = {
            "https://m.facebook.com/lazz/?ref=1": ("facebook", "https://www.facebook.com/lazz"),
            "https://facebook.com/profile.php?id=12345&x=1": ("facebook", "https://www.facebook.com/profile.php?id=12345"),
            "https://www.linkedin.com/company/lazz/about/": ("linkedin", "https://www.linkedin.com/company/lazz"),
            "https://twitter.com/lazz": ("x", "https://x.com/lazz"),
            "https://www.youtube.com/@lazz": ("youtube", "https://www.youtube.com/@lazz"),
            "https://www.tiktok.com/@lazz": ("tiktok", "https://www.tiktok.com/@lazz"),
        }
        for url, expected in cases.items():
            self.assertEqual(normalize_social(url), expected, url)
        for url in ("https://facebook.com/", "https://facebook.com/sharer.php?u=x", "https://www.instagram.com/p/abc/",
                    "https://linkedin.com/shareArticle?url=x", "https://x.com/intent/tweet", "javascript:alert(1)",
                    "https://evil.example/facebook.com/lazz", "https://youtube.com/watch?v=1"):
            self.assertIsNone(normalize_social(url), url)

    def test_whatsapp_numbers_only_from_click_to_chat_links(self):
        self.assertEqual(whatsapp_number("https://wa.me/8801911444555"), "+8801911444555")
        self.assertEqual(whatsapp_number("https://api.whatsapp.com/send?phone=8801911444555&text=x"), "+8801911444555")
        self.assertEqual(whatsapp_number("https://wa.me/message/ABCDEF"), "")
        self.assertEqual(whatsapp_number("tel:+8801911444555"), "")

    def test_email_ranking(self):
        ranked = rank_emails(["x@gmail.com", "info@a.example", "ali@a.example", "sales@other.example",
                              "sales@a.example", "no-reply@a.example", "u@sentry.io", "bad@@x"], "a.example")
        self.assertEqual(ranked, ["sales@a.example", "info@a.example", "ali@a.example", "sales@other.example",
                                  "x@gmail.com"])

    def test_hidden_and_script_content_is_still_ignored(self):
        html = '<div hidden>secret@a.example</div><script>var e="js@a.example"</script><p>ok@a.example</p>'
        self.assertEqual(parse_html(html, "https://a.example/").emails, ["ok@a.example"])


class PhoneTests(unittest.TestCase):
    def test_bangladesh_behaviour_is_unchanged(self):
        self.assertEqual(normalize_phone("01711-123456"), "+8801711123456")
        self.assertEqual(normalize_phone("+880 1711 123456"), "+8801711123456")
        self.assertEqual(normalize_phone("008801711123456"), "+8801711123456")
        self.assertEqual(normalize_phone("1711123456"), "+8801711123456")
        self.assertEqual(normalize_phone("123"), "")
        self.assertEqual(normalize_phone(""), "")

    def test_default_country_comes_from_the_market(self):
        self.assertEqual(normalize_phone("098765 43210", "India"), "+919876543210")
        self.assertEqual(normalize_phone("9876543210", "in"), "+919876543210")
        self.assertEqual(normalize_phone("(415) 555-2671", "United States"), "+14155552671")
        self.assertEqual(normalize_phone("020 7946 0958", "44"), "+442079460958")
        self.assertEqual(normalize_phone("+8801711123456", "India"), "+8801711123456")  # international stays
        self.assertEqual(normalize_phone("0044 20 7946 0958", "Bangladesh"), "+442079460958")
        self.assertEqual(calling_code("Narnia"), "880")
        self.assertEqual(calling_code("+971"), "971")

    def test_phone_status(self):
        self.assertEqual(phone_status("01711-123456"), "Mobile")
        self.assertEqual(phone_status("+8802-5551234"), "Landline")
        self.assertEqual(phone_status("0171112"), "Check number")
        self.assertEqual(phone_status("9876543210", "India"), "Valid")
        self.assertEqual(phone_status(""), "")

    def test_email_status(self):
        self.assertEqual(email_status("sales@lazz.example", "https://www.lazz.example"), "Role address (company)")
        self.assertEqual(email_status("ali@lazz.example", "lazz.example"), "Company address")
        self.assertEqual(email_status("ali@other.example", "lazz.example"), "Other domain")
        self.assertEqual(email_status("x@gmail.com"), "Free mailbox")
        self.assertEqual(email_status("nope"), "Invalid")
        self.assertEqual(email_status(None), "")


if __name__ == "__main__":
    unittest.main()
