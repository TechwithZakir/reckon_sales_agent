"""Support assistant knowledge overview (API and page card), the unique-index patch, and "no sources means no answer" (CA4)."""
import ast
import importlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parents[1]))

import conv_ca1_support as S  # noqa: E402

APP = Path(__file__).parents[1] / "reckon_sales_agent"


def summary(**over):
    base = {"sources": {"total": 3, "by_status": {"Active": 2, "Failed": 1}, "by_kind": {"FAQ": 3}},
            "chunks": {"total": 12, "embedded": 12, "flagged": 0, "by_language": {"en": 12, "bn": 0, "banglish": 0}},
            "embeddings": {"available": True, "state": "Done", "capacity": 3000}, "last_indexed_at": "2026-12-14 10:00:00",
            "stale": 1, "attention": [{"source": "S1", "title": "Shipping page", "problem": "Showing the last saved copy."}]}
    base.update(over)
    return base


class PlainSummary(unittest.TestCase):
    def setUp(self):
        from reckon_sales_agent.conversations.assistant import knowledge

        self.K = knowledge

    def test_a_site_with_problems_says_how_many_sources_need_a_look(self):
        out = self.K.plain_summary(summary())
        self.assertEqual((out["sources"], out["passages"], out["failed"], out["stale"]), (3, 12, 1, 1))
        self.assertIn("2 of your 3 sources need a look", out["headline"])
        self.assertEqual(out["mode"], "Keyword and Claude")
        self.assertFalse(out["embedding_on"])            # vector search is not the chosen mode
        self.assertEqual(out["attention"][0]["title"], "Shipping page")

    def test_every_retrieval_mode_has_a_plain_label_and_a_bangla_string(self):
        import csv

        with open(APP / "translations" / "bn.csv", encoding="utf-8", newline="") as handle:
            bangla = {row[0] for row in csv.reader(handle) if len(row) > 1}
        for mode in ("Keyword and Claude", "All articles to Claude", "Vector search"):
            out = self.K.plain_summary(summary(mode=mode))
            self.assertEqual(out["mode"], mode)
            self.assertIn(out["mode_label"], bangla)
            self.assertIn(out["mode_text"], bangla)
        vector = self.K.plain_summary(summary(mode="Vector search"))
        self.assertTrue(vector["embedding_on"])
        none = self.K.plain_summary(summary(mode="Vector search", embeddings={"available": False, "state": "Not used", "capacity": 1}))
        self.assertIn("No embeddings provider", " ".join(none["mode_notes"]))
        big = self.K.plain_summary(summary(mode="All articles to Claude", all_fits=False))
        self.assertIn("too many", " ".join(big["mode_notes"]))

    def test_nothing_added_yet_and_all_good(self):
        empty = self.K.plain_summary(summary(sources={"total": 0, "by_status": {}, "by_kind": {}}, stale=0, attention=[]))
        self.assertIn("knows nothing yet", empty["headline"])
        good = self.K.plain_summary(summary(stale=0, attention=[], sources={"total": 2, "by_status": {"Active": 2}, "by_kind": {}}))
        self.assertIn("All 2 sources are up to date", good["headline"])

    def test_embedding_off_and_every_state_has_a_plain_sentence(self):
        off = self.K.plain_summary(summary(embeddings={"available": False, "state": "Not used", "capacity": 3000}))
        self.assertFalse(off["embedding_on"])
        self.assertIn("words", off["embedding_text"])
        for state in ("Not used", "Pending", "Done", "Budget reached", "Cap reached", "Error"):
            text = self.K.plain_summary(summary(embeddings={"available": True, "state": state, "capacity": 1}))["embedding_text"]
            self.assertTrue(text and not any(w in text for w in ("embedding", "vector", "cosine", "RRF")), text)

    def test_the_result_is_json_safe(self):
        json.dumps(self.K.plain_summary(summary()))


class SourceStates(unittest.TestCase):
    NOW = None

    def state(self, **row):
        from datetime import datetime

        from reckon_sales_agent.conversations.assistant import knowledge

        return knowledge.source_state(row, datetime(2026, 12, 16, 12, 0))

    def test_every_state_has_a_label_a_tone_and_a_plain_sentence(self):
        from datetime import datetime, timedelta

        now = datetime(2026, 12, 16, 12, 0)
        cases = {
            "Ready": dict(status="Active", chunk_count=4, last_indexed_at=now - timedelta(days=2), source_type="FAQ"),
            "Reading": dict(status="Processing"),
            "Paused": dict(status="Paused"),
            "Could not be read": dict(status="Failed", error="That page could not be read. Check the address and try again."),
            "Out of date": dict(status="Active", stale=1, stale_since=now - timedelta(days=5), error="Showing the last saved copy."),
            "Partly read": dict(status="Active", chunk_count=400, error="Partly read: only the first 400 passages are used."),
        }
        for label, row in cases.items():
            out = self.state(**row)
            self.assertEqual(out["state"], label)
            self.assertIn(out["tone"], ("green", "orange", "red", "gray"))
            self.assertEqual(out["text"], out["template"].format(*out["args"]))
            for word in ("Traceback", "Exception", "None", "stale_since"):
                self.assertNotIn(word, out["text"])

    def test_out_of_date_says_how_long_the_old_copy_is_still_used(self):
        from datetime import datetime, timedelta

        now = datetime(2026, 12, 16, 12, 0)
        out = self.state(status="Active", stale=1, stale_since=now - timedelta(days=40), error="x")
        self.assertIn("5 days", out["text"])
        gone = self.state(status="Active", stale=1, stale_since=now - timedelta(days=60), error="x")
        self.assertIn("about to stop", gone["text"])

    def test_a_web_page_says_how_often_it_refreshes_and_a_failed_one_says_what_to_do(self):
        from datetime import datetime, timedelta

        now = datetime(2026, 12, 16, 12, 0)
        web = self.state(status="Active", chunk_count=3, last_indexed_at=now - timedelta(days=1), source_type="Web page", refresh_days=7)
        self.assertIn("every 7 days", web["text"])
        self.assertIn("Read yesterday", web["text"])
        self.assertIn("press Refresh", self.state(status="Failed", error="Boom.")["text"])

    def test_size_limit_messages_give_the_numbers(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        from reckon_sales_agent.conversations.assistant import knowledge

        with self.assertRaises(ValidationFailed) as ctx:
            knowledge.validate_document("big.pdf", 12 * 1048576)
        message = ctx.exception.message_for_user
        self.assertIn("12.0 MB", message)
        self.assertIn("10 MB", message)
        self.assertEqual(knowledge.validate_document("ok.pdf", 1048576), ".pdf")

    def test_every_state_sentence_and_label_has_a_bangla_string(self):
        import csv
        from datetime import datetime, timedelta

        from reckon_sales_agent.conversations.assistant import knowledge

        with open(APP / "translations" / "conv_ca7_bn.csv", encoding="utf-8", newline="") as handle:
            bangla = {row[0]: row[1] for row in csv.reader(handle) if len(row) > 1}
        now = datetime(2026, 12, 16, 12, 0)
        rows = [dict(status="Paused"), dict(status="Processing"), dict(status="Failed", error="x"),
                dict(status="Active", stale=1, stale_since=now - timedelta(days=3)),
                dict(status="Active", stale=1, stale_since=now - timedelta(days=90)),
                dict(status="Active", error="Partly read: z", chunk_count=1)]
        for kind in ("FAQ", "Web page"):
            for age in (0, 1, 5, None):
                rows.append(dict(status="Active", chunk_count=3, source_type=kind, refresh_days=7,
                                 last_indexed_at=None if age is None else now - timedelta(days=age)))
        for row in rows:
            out = knowledge.source_state(row, now)
            self.assertIn(out["state"], bangla)
            if out["template"] != "{0}":
                self.assertIn(out["template"], bangla, out["template"])
                # the same placeholders in the Bangla sentence
                for i in range(len(out["args"])):
                    self.assertIn("{" + str(i) + "}", bangla[out["template"]], out["template"])

    def test_the_page_shows_the_state_sentence_translated(self):
        js = (APP / "reckon_sales_agent" / "page" / "support_assistant" / "support_assistant.js").read_text(encoding="utf-8")
        self.assertIn("state_template", js)
        self.assertIn("__(r.state_template, r.state_args)", js)


class Overview(unittest.TestCase):
    def setUp(self):
        self.w = S.World().install()
        self.addCleanup(self.w.uninstall)
        self.w.frappe.conf = {}
        from reckon_sales_agent.conversations.assistant import admin

        self.admin = admin
        self.w.add("Conv Knowledge Source", "S1", company="Acme", title="FAQ", source_type="FAQ", status="Active", chunk_count=2,
                   embedding_state="Not used")
        self.w.add("Conv Knowledge Source", "S2", company="Rival", title="Secret", source_type="FAQ", status="Failed",
                   error="Rival only")

    def ctx(self, role, company="Acme"):
        from reckon_sales_agent.conversations.types import UserCtx

        return UserCtx(user="u@x.com", company=company, role=role, teams=(), inboxes=())

    def test_an_admin_sees_only_their_own_company(self):
        out = self.admin.knowledge_overview("Acme", self.ctx("admin"))
        self.assertEqual(out["sources"], 1)
        self.assertEqual(out["failed"], 0)
        self.assertNotIn("Rival", json.dumps(out))
        self.assertFalse(out["embedding_on"])

    def test_someone_without_the_right_is_refused(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied

        for role in ("agent", "viewer"):
            with self.assertRaises(PermissionDenied):
                self.admin.knowledge_overview("Acme", self.ctx(role))


class ApiSurface(unittest.TestCase):
    def test_the_whitelisted_function_takes_no_company_and_checks_the_right(self):
        tree = ast.parse((APP / "api_v1_conversations_ai.py").read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "get_knowledge_summary")
        self.assertEqual([a.arg for a in fn.args.args], [])
        body = ast.unparse(fn)
        self.assertIn("_require_user('manage_assistant')", body)
        self.assertIn("methods=['GET']", ast.unparse(fn.decorator_list[0]))
        self.assertIn("rate_limit", ast.unparse(fn.decorator_list[1]))

    def test_the_page_calls_it_and_shows_the_card(self):
        js = (APP / "reckon_sales_agent" / "page" / "support_assistant" / "support_assistant.js").read_text(encoding="utf-8")
        self.assertIn('call("get_knowledge_summary")', js)
        self.assertIn("sa-summary", js)
        self.assertIn("How the assistant finds articles", js)
        self.assertIn("Small help centre: Claude reads everything", js)
        self.assertIn("Advanced: needs a separate embeddings provider", js)


class UniqueIndexPatch(unittest.TestCase):
    def setUp(self):
        self.w = S.World().install()
        self.addCleanup(self.w.uninstall)
        self.created, self.have = [], set()
        db = self.w.frappe.db
        db.has_index = lambda table, name: name in self.have
        db.add_unique = None
        self.w.frappe.db.exists = lambda doctype, filters=None: doctype == "DocType" and True or None
        self.w.frappe.db.add_unique = lambda doctype, fields, constraint_name=None: self.created.append((doctype, tuple(fields), constraint_name))
        self.w.frappe.db.set_value = lambda doctype, name, field, value=None, update_modified=True: self.w.tables[doctype][name].update({field: value})
        self.patch = importlib.import_module("reckon_sales_agent.patches.add_help_unique_indexes")

    def test_duplicates_are_found_case_insensitively_and_empty_values_ignored(self):
        rows = [{"a": "X", "b": 1}, {"a": "x", "b": 1}, {"a": "y", "b": 1}, {"a": None, "b": 1}, {"a": None, "b": 1}, {"a": "", "b": 2}]
        self.assertEqual(self.patch.find_duplicates(rows, ("a", "b")), [("x", "1")])

    def test_clean_data_gets_every_index_and_a_second_run_changes_nothing(self):
        self.w.add("Help Article", "A1", portal="P", locale="en", slug="a")
        self.w.add("Help Article", "A2", portal="P", locale="bn", slug="a")
        self.w.add("Help Portal", "P", slug="acme", custom_domain="")
        self.w.add("Help Portal", "Q", slug="rival", custom_domain="help.rival.com")
        self.w.add("Conv Assistant Settings", "C1", company="Acme")
        report = self.patch.execute()
        self.assertEqual(len(self.created), 5)
        self.assertTrue(all("created" in line for line in report), report)
        self.assertIsNone(self.w.tables["Help Portal"]["P"]["custom_domain"])       # '' became NULL
        self.have.update(name for _d, _c, name in self.created)
        self.created.clear()
        self.assertTrue(all("already there" in line for line in self.patch.execute()))
        self.assertEqual(self.created, [])

    def test_existing_duplicates_are_reported_not_deleted_and_the_index_is_skipped(self):
        self.w.add("Help Article", "A1", portal="P", locale="en", slug="same")
        self.w.add("Help Article", "A2", portal="P", locale="en", slug="Same")
        self.w.add("Conv Assistant Settings", "C1", company="Acme")
        report = self.patch.execute()
        self.assertEqual(len(self.w.rows("Help Article")), 2)
        self.assertTrue(any("Help Article" in line and "index not created" in line for line in report), report)
        self.assertNotIn("unique_help_article_portal_locale_slug", [n for _d, _c, n in self.created])
        self.assertIn("unique_conv_assistant_settings_company", [n for _d, _c, n in self.created])
        self.assertTrue(any(t == "Unique index skipped" for t, _m in self.w.errors))


if __name__ == "__main__":
    unittest.main()
