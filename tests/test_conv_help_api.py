"""Help Center and Support assistant API: shape (static) and behaviour (Frappe stubbed) (CA4)."""
import ast
import importlib
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import media_fakes as M

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed

APP = Path(__file__).parents[1] / "reckon_sales_agent"
V1 = ("api_v1_conversations_help.py", "api_v1_conversations_ai.py")
PUBLIC = "api_help_public.py"
FORBIDDEN = {"company", "tenant", "tenant_id", "company_name"}
READ_PREFIXES = ("get_", "list_")


def functions(name):
    tree = ast.parse((APP / name).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            deco = [ast.unparse(d) for d in node.decorator_list]
            if any("whitelist" in d for d in deco):
                yield node, deco


def calls(node):
    return {ast.unparse(c.func) for c in ast.walk(node) if isinstance(c, ast.Call)}


class Shape(unittest.TestCase):
    def test_no_function_takes_a_company_from_the_browser(self):
        for name in (*V1, PUBLIC):
            for node, _ in functions(name):
                params = {a.arg for a in node.args.args + node.args.kwonlyargs}
                self.assertFalse(params & FORBIDDEN, f"{name}:{node.name}")

    def test_every_function_names_its_methods_and_is_rate_limited(self):
        for name in (*V1, PUBLIC):
            for node, deco in functions(name):
                text = " ".join(deco)
                self.assertIn("methods=", text, f"{name}:{node.name}")
                self.assertIn("rate_limit", text, f"{name}:{node.name}")

    def test_reads_are_get_and_writes_are_post(self):
        for name in V1:
            for node, deco in functions(name):
                wants = "GET" if node.name.startswith(READ_PREFIXES) else "POST"
                self.assertIn(wants, " ".join(deco), f"{name}:{node.name}")

    def test_the_company_and_role_come_from_the_server_in_every_desk_function(self):
        for name in V1:
            for node, _ in functions(name):
                found = calls(node)
                self.assertIn("_require_user", " ".join(found), f"{name}:{node.name}")
                self.assertIn("_company", " ".join(found), f"{name}:{node.name}")

    def test_guests_only_in_the_public_module_and_only_reads_of_published_things(self):
        for name in V1:
            for node, deco in functions(name):
                self.assertNotIn("allow_guest", " ".join(deco), f"{name}:{node.name}")
        names = {node.name for node, deco in functions(PUBLIC) if "allow_guest=True" in " ".join(deco)}
        self.assertEqual(names, {"help_search", "help_feedback", "sitemap", "robots"})

    def test_public_functions_resolve_the_portal_before_anything_else(self):
        for node, _ in functions(PUBLIC):
            if node.name in ("help_search", "help_feedback"):
                self.assertIn("_public_portal", calls_in_order(node), node.name)

    def test_nothing_returns_a_secret_by_name(self):
        for name in (*V1, PUBLIC):
            text = (APP / name).read_text(encoding="utf-8")
            for word in ("access_token", "refresh_token", "client_secret", "api_key", "get_password", "drive_file_id"):
                self.assertNotIn(word, text, f"{name}: {word}")

    def test_the_upload_is_never_saved_as_a_frappe_file(self):
        text = (APP / "api_v1_conversations_ai.py").read_text(encoding="utf-8")
        for bad in ("save_file", "File\"", "frappe.get_doc({\"doctype\": \"File", "write_bytes", "open("):
            self.assertNotIn(bad, text)


def calls_in_order(node):
    return [ast.unparse(c.func) for c in ast.walk(node) if isinstance(c, ast.Call)]


class Behaviour(unittest.TestCase):
    def setUp(self):
        self.state = {"roles": M.MANAGER}
        stubs = M.frappe_stub(self.state)
        stubs["frappe"].local = SimpleNamespace(response={})
        self.patch = patch.dict(sys.modules, stubs)
        self.patch.start()
        for name in ("reckon_sales_agent.api_v1_conversations_ai", "reckon_sales_agent.api_v1_conversations_help",
                     "reckon_sales_agent.api_help_public"):
            sys.modules.pop(name, None)
        self.ai = importlib.import_module("reckon_sales_agent.api_v1_conversations_ai")
        self.help = importlib.import_module("reckon_sales_agent.api_v1_conversations_help")
        self.public = importlib.import_module("reckon_sales_agent.api_help_public")
        self.ctx = SimpleNamespace(user="m@x.com", company="Acme", role="manager")

    def tearDown(self):
        self.patch.stop()
        for name in ("api_v1_conversations_ai", "api_v1_conversations_help", "api_help_public"):
            sys.modules.pop(f"reckon_sales_agent.{name}", None)

    def test_the_company_is_the_users_never_the_request(self):
        seen = {}

        class Admin:
            @staticmethod
            def list_sources(company):
                seen["company"] = company
                return []

        with patch.object(self.ai, "_require_user", lambda action="view": self.ctx), patch.object(self.ai, "_admin", lambda: Admin):
            out = self.ai.list_sources()
        self.assertEqual(out, {"ok": True, "data": {"items": []}})
        self.assertEqual(seen["company"], "Acme")

    def test_refusals_become_plain_sentences(self):
        def deny(action="view"):
            raise PermissionDenied("Ask an admin.")

        with patch.object(self.ai, "_require_user", deny):
            out = self.ai.get_assistant_settings()
        self.assertEqual(out["ok"], False)
        self.assertEqual(out["error"], "Ask an admin.")
        self.assertEqual(sys.modules["frappe"].local.response["http_status_code"], 403)

    def test_validation_errors_are_plain(self):
        class Admin:
            @staticmethod
            def save_settings(company, ctx, data, confirm):
                raise ValidationFailed("Please enter a number from 1 to 50.")

        with patch.object(self.ai, "_require_user", lambda action="view": self.ctx), patch.object(self.ai, "_admin", lambda: Admin):
            out = self.ai.save_assistant_settings(data='{"max_ai_turns_per_conversation": 99}')
        self.assertEqual(out, {"ok": False, "error": "Please enter a number from 1 to 50."})

    def test_a_bad_json_argument_is_a_plain_error(self):
        with patch.object(self.ai, "_require_user", lambda action="view": self.ctx):
            out = self.ai.save_assistant_settings(data="{not json")
        self.assertEqual(out["ok"], False)

    def test_article_actions_are_a_closed_list(self):
        with patch.object(self.help, "_require_user", lambda action="view": self.ctx):
            out = self.help.article_action(id="A1", action="delete-everything")
        self.assertEqual(out["ok"], False)

    def test_public_search_of_an_unknown_help_center_says_not_found_and_nothing_else(self):
        with patch("reckon_sales_agent.conversations.helpcenter.portals.resolve_portal", lambda host, path: None), \
                patch.object(sys.modules["frappe"], "request", SimpleNamespace(host="x.example"), create=True):
            out = self.public.help_search(portal="nope", q="refund")
        self.assertEqual(out, {"ok": False, "error": "That help center was not found."})

    def test_upload_over_the_limit_is_refused_without_keeping_it(self):
        class File:
            filename = "big.pdf"
            mimetype = "application/pdf"
            stream = SimpleNamespace(read=lambda n: b"x" * n)

        request = SimpleNamespace(files={"file": File()})
        with patch.object(sys.modules["frappe"], "request", request, create=True), self.assertRaises(ValidationFailed):
            self.ai._uploaded_file()

    def test_playground_and_copilot_calls_have_the_tighter_limit(self):
        for fn in ("playground", "suggest_reply", "summarize", "rewrite", "translate", "suggest_labels"):
            self.assertEqual(getattr(self.ai, fn)._rate, (30, 60), fn)


if __name__ == "__main__":
    unittest.main()
