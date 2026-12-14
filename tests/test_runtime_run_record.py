"""Agent Execution DocType and API wiring, checked from the files (no bench)."""
import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
APP = ROOT / "reckon_sales_agent"
DOCTYPE = APP / "reckon_sales_agent" / "doctype" / "agent_execution"

from reckon_sales_agent.runtime import state as st  # noqa: E402


class RunRecordTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((DOCTYPE / "agent_execution.json").read_text(encoding="utf-8"))
        self.fields = {f["fieldname"]: f for f in self.doc["fields"]}

    def test_company_is_required_and_linked(self):
        company = self.fields["company"]
        self.assertEqual((company["fieldtype"], company["options"], company.get("reqd")), ("Link", "Company", 1))

    def test_has_the_fields_the_contract_names(self):
        for name in ("status", "trace_id", "thread_ref", "heartbeat", "error_summary"):
            self.assertIn(name, self.fields)

    def test_status_options_match_the_runtime_states(self):
        options = self.fields["status"]["options"].split("\n")
        self.assertEqual(options, list(st.STATUS_LABELS_TO_STATE))
        self.assertEqual(set(st.STATUS_LABELS_TO_STATE.values()), set(st.STATUSES))

    def test_every_field_in_field_order_exists_and_server_fields_are_read_only(self):
        self.assertEqual(self.doc["field_order"], list(self.fields))
        for name, field in self.fields.items():
            if field["fieldtype"] != "Section Break":
                self.assertEqual(field.get("read_only"), 1, name)

    def test_no_role_can_create_edit_or_delete_through_the_api(self):
        for perm in self.doc["permissions"]:
            for right in ("create", "write", "delete", "submit", "share"):
                self.assertFalse(perm.get(right), (perm["role"], right))

    def test_controller_forbids_delete_and_uses_the_transition_rules(self):
        source = (DOCTYPE / "agent_execution.py").read_text(encoding="utf-8")
        self.assertIn("on_trash", source)
        self.assertIn("can_move", source)

    def test_ports_status_labels_match_the_doctype(self):
        source = (APP / "runtime" / "ports.py").read_text(encoding="utf-8")
        for label in self.fields["status"]["options"].split("\n"):
            self.assertIn(f'"{label}"', source)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tree = ast.parse((APP / "api_v1_agents.py").read_text(encoding="utf-8"))

    def functions(self):
        return {n.name: n for n in self.tree.body if isinstance(n, ast.FunctionDef)}

    def test_the_four_endpoints_are_whitelisted(self):
        funcs = self.functions()
        for name in ("create_execution", "get_execution", "resume_execution", "cancel_execution"):
            decorators = [ast.unparse(d) for d in funcs[name].decorator_list]
            self.assertTrue(any("frappe.whitelist" in d for d in decorators), name)

    def test_no_endpoint_accepts_a_company_from_the_browser(self):
        for name, fn in self.functions().items():
            params = {a.arg for a in fn.args.args + fn.args.kwonlyargs}
            self.assertFalse(params & {"company", "tenant", "tenant_id", "user", "user_id"}, name)

    def test_company_comes_from_the_session(self):
        for name, fn in self.functions().items():
            if any("frappe.whitelist" in ast.unparse(d) for d in fn.decorator_list):
                self.assertIn("current_company()", ast.unparse(fn), name)

    def test_state_changing_endpoints_are_post_only(self):
        funcs = self.functions()
        for name in ("create_execution", "resume_execution", "cancel_execution"):
            self.assertIn("POST", ast.unparse(funcs[name].decorator_list[0]))

    def test_enqueue_uses_the_contract_arguments(self):
        source = (APP / "runtime" / "ports.py").read_text(encoding="utf-8")
        self.assertIn("enqueue_after_commit=True", source)
        self.assertIn("execution_id=execution_id", source)


if __name__ == "__main__":
    unittest.main()
