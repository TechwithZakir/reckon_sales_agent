"""CA1: the four API files, checked from their source (no Frappe needed): every endpoint is whitelisted with an explicit
method and a rate limit, none accepts a Company or tenant, reads are GET and writes are POST, and the answers go through
``respond`` so errors are plain sentences."""
import ast
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

APP = Path(__file__).parents[1] / "reckon_sales_agent"
FILES = ["api_v1_conversations.py", "api_v1_conversations_messages.py", "api_v1_conversations_config.py",
         "api_v1_conversations_reports.py"]
FORBIDDEN_PARAMS = {"company", "tenant", "site", "company_name", "tenant_id"}
READ_PREFIXES = ("list_", "get_", "export_", "search_", "contact_panel", "overview", "by_", "sla", "csat", "assistant")


def endpoints():
    out = []
    for name in FILES:
        tree = ast.parse((APP / name).read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            decorators = {ast.unparse(d.func if isinstance(d, ast.Call) else d): d for d in node.decorator_list}
            if "frappe.whitelist" in decorators:
                out.append((name, node, decorators))
    return out


class Wiring(unittest.TestCase):
    def test_there_are_endpoints(self):
        self.assertGreater(len(endpoints()), 60)

    def test_every_endpoint_has_method_and_rate_limit(self):
        for name, node, dec in endpoints():
            call = dec["frappe.whitelist"]
            methods = [ast.literal_eval(k.value) for k in getattr(call, "keywords", []) if k.arg == "methods"]
            self.assertTrue(methods and methods[0] in (["GET"], ["POST"]), f"{name}:{node.name} needs one method")
            self.assertIn("rate_limit", dec, f"{name}:{node.name} needs a rate limit")

    def test_no_endpoint_accepts_a_company(self):
        for name, node, _ in endpoints():
            args = [a.arg for a in node.args.args + node.args.kwonlyargs]
            self.assertFalse(FORBIDDEN_PARAMS & set(args), f"{name}:{node.name} takes {args}")
            self.assertFalse(node.args.kwarg, f"{name}:{node.name} takes **kwargs")

    def test_reads_are_get_and_writes_are_post(self):
        for name, node, dec in endpoints():
            method = ast.literal_eval(next(k.value for k in dec["frappe.whitelist"].keywords if k.arg == "methods"))[0]
            wants = "GET" if node.name.startswith(READ_PREFIXES) else "POST"
            self.assertEqual(method, wants, f"{name}:{node.name}")

    def test_answers_go_through_respond(self):
        for name, node, _ in endpoints():
            source = ast.unparse(node)
            self.assertTrue("respond(" in source or "_write(" in source or "_read(" in source
                            or "_save(" in source or "_delete(" in source or "_dimension(" in source, f"{name}:{node.name}")

    def test_every_endpoint_names_the_role_it_needs(self):
        for name, node, dec in endpoints():
            self.assertTrue("_require_role" in dec, f"{name}:{node.name} has no _require_role")

    def test_company_comes_from_the_server_context(self):
        for name in FILES:
            text = (APP / name).read_text(encoding="utf-8")
            self.assertNotIn("frappe.form_dict.get(\"company\"", text)
            self.assertNotIn("request.args", text)

    def test_no_message_body_in_logs(self):
        for name in FILES:
            tree = ast.parse((APP / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and ast.unparse(node.func).endswith(("log_error", "logger.info", "logger.error")):
                    self.assertNotIn("text", ast.unparse(node), f"{name}: {ast.unparse(node)[:80]}")

    def test_core_names_exist(self):
        names = {n.name for _, n, _ in endpoints()}
        for want in ("list_conversations", "get_counts", "list_changes", "set_status", "assign", "send_reply", "add_note",
                     "run_macro", "approve_draft", "list_labels", "save_rule", "overview", "export_csv", "erase_contact"):
            self.assertIn(want, names)

    def test_endpoint_names_are_unique_per_file(self):
        for name in FILES:
            seen = [n.name for f, n, _ in endpoints() if f == name]
            self.assertEqual(len(seen), len(set(seen)), name)


if __name__ == "__main__":
    unittest.main()
