"""The article editor is a plain writing screen reached from the Help Center page (CA4).

The route "help-article" is read by Frappe as the Help Article record (raw form), so the editor lives at
#/help-center/article/<id>. These checks read the screen code; no browser is needed.
"""
import csv
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1] / "reckon_sales_agent"
EDITOR = (ROOT / "public" / "js" / "conv" / "help_article_editor.js").read_text(encoding="utf-8")
CENTER = (ROOT / "reckon_sales_agent" / "page" / "help_center" / "help_center.js").read_text(encoding="utf-8")
OLD_PAGE = (ROOT / "reckon_sales_agent" / "page" / "help_article" / "help_article.js").read_text(encoding="utf-8")


class EditorScreen(unittest.TestCase):
    def test_new_article_opens_the_editor_not_the_raw_record(self):
        self.assertIn('frappe.set_route("help-center", "article", "new")', CENTER)
        self.assertNotIn('set_route("help-article"', CENTER)
        self.assertNotIn('set_route("help-article"', EDITOR)
        self.assertIn('route[1] === "article"', CENTER)

    def test_the_old_page_only_redirects(self):
        self.assertIn('frappe.set_route("help-center", "article"', OLD_PAGE)
        self.assertNotIn("frappe.call", OLD_PAGE)

    def test_the_fields_are_plain(self):
        for label in ('__("Title")', '__("Language")', '__("Topic")', '__("Text")', '__("Preview")', '__("Save draft")', '__("Publish")'):
            self.assertIn(label, EDITOR)
        self.assertIn('<option value="${l}"', EDITOR)  # the languages come from the help center, English and Bangla
        self.assertIn("ha-preview", EDITOR)

    def test_the_web_address_is_never_asked_or_sent(self):
        self.assertNotIn("ha-slug", EDITOR)
        self.assertNotIn("slug", re.sub(r"//.*", "", EDITOR).split("function payload")[1].split("class Editor")[0].replace("never shown", ""))
        self.assertNotIn('data.slug', EDITOR)

    def test_publish_saves_first_so_a_new_article_can_be_published_at_once(self):
        run = EDITOR.split("act(action) {")[1].split("translate()")[0]
        self.assertLess(run.index("this.save()"), run.index('call("article_action"'))
        self.assertIn("rsa_ui_ask", run)  # publishing and archiving ask first, with a named button and a Cancel

    def test_the_editor_does_not_hold_an_ai_key_or_call_a_model(self):
        for word in ("api_key", "openai", "anthropic"):
            self.assertNotIn(word, EDITOR.lower())

    def test_every_text_has_a_bangla_row(self):
        known = set()
        for path in (ROOT / "translations").glob("*.csv"):
            with open(path, encoding="utf-8", newline="") as f:
                known.update(r[0] for r in csv.reader(f) if r)
        texts = set(re.findall(r'__\("((?:[^"\\]|\\.)*)"', EDITOR + CENTER))
        self.assertEqual(sorted(t for t in texts if t not in known), [])


if __name__ == "__main__":
    unittest.main()
