"""A missing help page on a real help center is a friendly 404 with the way back, in both languages (CA4)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.conversations.helpcenter.strings import STRINGS, strings_for  # noqa: E402

ROOT = Path(__file__).parents[1] / "reckon_sales_agent" / "www" / "help"


class NotFoundPage(unittest.TestCase):
    def test_both_languages_have_the_same_texts(self):
        self.assertEqual(set(STRINGS["en"]), set(STRINGS["bn"]))

    def test_the_not_found_texts_are_plain_and_translated(self):
        for locale in ("en", "bn"):
            t = strings_for(locale)
            self.assertTrue(t["not_found"] and t["not_found_help"] and t["back"])
        self.assertNotEqual(strings_for("en")["not_found_help"], strings_for("bn")["not_found_help"])

    def test_a_missing_article_or_category_renders_a_page_not_a_bare_error(self):
        code = (ROOT / "index.py").read_text(encoding="utf-8")
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('page["kind"] = "notfound"', code)
        self.assertIn('http_status_code"] = 404', code)
        self.assertIn('h.kind == "notfound"', page)
        self.assertIn("t.not_found_help", page)
        # It is never indexed, and an unknown help center still gives the plain 404 (nothing is revealed about it).
        self.assertIn("noindex = True", code)
        self.assertIn("if not ref:\n        raise frappe.DoesNotExistError", code.replace("\r\n", "\n"))


if __name__ == "__main__":
    unittest.main()
