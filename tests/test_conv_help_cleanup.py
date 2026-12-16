"""Help Center: archived pages do not linger in caches, never-published articles can be deleted, the Support assistant
headline is translatable (CA4, integration test B-17, B-18 and the delete request)."""
import ast
import csv
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.conversations.helpcenter.admin import can_delete_article  # noqa: E402

PKG = Path(__file__).parents[1] / "reckon_sales_agent"


def _cache_control():
    """The pure cache rule from www/help/index.py, loaded without Frappe."""
    tree = ast.parse((PKG / "www" / "help" / "index.py").read_text(encoding="utf-8"))
    keep = [n for n in tree.body if (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("CACHE_LISTS", "CACHE_ARTICLE"))
            or (isinstance(n, ast.FunctionDef) and n.name == "cache_control")]
    ns: dict = {}
    exec(compile(ast.Module(keep, []), "index.py", "exec"), ns)  # noqa: S102 - our own source
    return ns


class PublicCache(unittest.TestCase):
    def test_article_pages_are_always_rechecked(self):
        ns = _cache_control()
        for kind, missing in (("article", False), ("notfound", True), ("category", True), ("home", True)):
            self.assertEqual(ns["cache_control"](kind, missing), "no-cache")

    def test_lists_are_kept_for_a_minute_at_most_and_never_served_stale(self):
        ns = _cache_control()
        for kind in ("home", "category", "search"):
            value = ns["cache_control"](kind)
            self.assertIn("max-age=60", value)
            self.assertNotIn("stale-while-revalidate", value)


class DeleteRule(unittest.TestCase):
    def test_only_never_published_drafts_and_reviews_can_be_deleted(self):
        self.assertTrue(can_delete_article("Draft", None))
        self.assertTrue(can_delete_article("In review", ""))
        self.assertFalse(can_delete_article("Draft", "2026-12-01 10:00:00"))  # was public once: archive instead
        for status in ("Published", "Archived", None):
            self.assertFalse(can_delete_article(status, None))

    def test_the_endpoint_checks_company_and_manager_rights_and_audits(self):
        code = (PKG / "conversations" / "helpcenter" / "admin.py").read_text(encoding="utf-8")
        body = code.split("def delete_article")[1].split("# ----")[0]
        self.assertIn("_need_manage(ctx)", body)
        self.assertIn('row["company"] != company', body)
        self.assertIn("service.audit(", body)
        self.assertIn("help_article_deleted", body)
        api = (PKG / "api_v1_conversations_help.py").read_text(encoding="utf-8")
        self.assertIn("def delete_article", api)

    def test_the_editor_confirms_in_plain_words_before_deleting(self):
        js = (PKG / "public" / "js" / "conv" / "help_article_editor.js").read_text(encoding="utf-8")
        remove = js.split("remove() {")[1].split("translate()")[0]
        self.assertLess(remove.index("frappe.confirm"), remove.index('call("delete_article"'))
        self.assertIn("can_delete", js)


class AssistantHeadline(unittest.TestCase):
    def test_the_headline_is_built_from_translatable_sentences(self):
        js = (PKG / "reckon_sales_agent" / "page" / "support_assistant" / "support_assistant.js").read_text(encoding="utf-8")
        self.assertIn("headline(sum)", js)
        known = set()
        for path in (PKG / "translations").glob("*.csv"):
            with open(path, encoding="utf-8", newline="") as f:
                known.update(r[0] for r in csv.reader(f) if r)
        for text in ("{0} of your {1} sources need a look.", "All {0} sources are up to date.", "Last refreshed", "never"):
            self.assertIn(text, known)


if __name__ == "__main__":
    unittest.main()
