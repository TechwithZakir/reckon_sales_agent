"""Every public page answers a missing thing with one plain 404: no "Server Error", no traceback, no file path, no hint about
what exists (CA4). Checked on the page text itself and on the code of every public route."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.conversations.helpcenter.plain404 import (  # noqa: E402
    NO_LEAK_HEADERS,
    TEXT,
    plain_404_html,
)

APP = Path(__file__).parents[1] / "reckon_sales_agent"
WWW = APP / "www"
LEAKS = re.compile(r"traceback|server error|there was an error|\.py\b|\\\\|/home/|frappe-bench|site-packages|exception|DoesNotExist|"
                   r"private|archived|not published|unpublished", re.I)


class PlainPage(unittest.TestCase):
    def test_the_body_has_no_traceback_path_or_reason(self):
        body = plain_404_html()
        self.assertNotRegex(body, LEAKS)
        self.assertNotIn("Traceback", body)
        self.assertNotIn("File \"", body)

    def test_it_says_the_same_thing_for_every_missing_thing_and_links_to_the_main_site(self):
        body = plain_404_html()
        self.assertIn(TEXT["en"][0], body)
        self.assertIn(TEXT["bn"][0], body)
        self.assertIn('href="/"', body)
        self.assertEqual(body, plain_404_html())      # nothing in it depends on the portal, the id or the reason

    def test_a_home_link_is_escaped(self):
        self.assertNotIn("<script", plain_404_html('"><script>alert(1)</script>'))

    def test_it_is_never_cached_or_indexed(self):
        self.assertEqual(NO_LEAK_HEADERS["Cache-Control"], "no-store")
        self.assertIn("noindex", NO_LEAK_HEADERS["X-Robots-Tag"])


class Routes(unittest.TestCase):
    def read(self, *parts):
        return (APP.joinpath(*parts)).read_text(encoding="utf-8").replace("\r\n", "\n")

    def test_the_help_route_never_raises_for_a_missing_portal_or_page(self):
        code = self.read("www", "help", "index.py")
        self.assertNotIn("raise frappe.DoesNotExistError", code)
        self.assertIn("if not ref:\n        return _plain_404(context)", code)
        self.assertIn('if route.kind == "notfound":\n        return _plain_404(context)', code)
        html = self.read("www", "help", "index.html")
        self.assertTrue(html.startswith("{% if not_found %}{{ plain_404 | safe }}{% else %}"))
        self.assertTrue(html.rstrip().endswith("{% endif %}"))

    def test_the_short_links_and_forms_use_the_same_page(self):
        for name in ("f", "l"):
            self.assertNotIn("raise frappe.DoesNotExistError", self.read("www", f"{name}.py"))
            self.assertIn("plain404.apply(context)", self.read("www", f"{name}.py"))
            self.assertTrue(self.read("www", f"{name}.html").startswith("{% if not_found %}"))

    def test_sitemap_and_robots_for_a_missing_help_center_are_a_plain_uncached_404(self):
        code = self.read("api_help_public.py")
        self.assertIn('_xml_response("Not found", "text/plain", 404)', code)
        self.assertIn('"User-agent: *\\nDisallow: /\\n", "text/plain", 404)', code)
        self.assertIn('else "no-store"', code)

    def test_the_public_api_answers_with_a_plain_sentence_not_an_exception(self):
        code = self.read("api_help_public.py")
        self.assertIn("That help center was not found.", code)
        self.assertNotIn("PermissionError", code)
        self.assertNotIn("DoesNotExistError", code)

    def test_pages_still_raising_a_bare_error_are_listed_so_none_is_forgotten(self):
        # chat/frame, chat/index and rate/index are guarded by the asset-version check (CA3 lane); they raise for a bad key or token.
        left = sorted(str(p.relative_to(WWW)).replace("\\", "/") for p in WWW.rglob("*.py")
                      if "raise frappe.DoesNotExistError" in p.read_text(encoding="utf-8"))
        self.assertEqual(left, ["chat/frame.py", "chat/index.py", "rate/index.py"])


if __name__ == "__main__":
    unittest.main()
