"""LC1: DocType JSON, registrations and a static guard on the API module (no Frappe needed)."""
import csv
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1] / "reckon_sales_agent"
sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent import constants  # noqa: E402

DOCTYPES = ROOT / "reckon_sales_agent" / "doctype"


def load(folder: str) -> dict:
    return json.loads((DOCTYPES / folder / f"{folder}.json").read_text(encoding="utf-8"))


def fields(definition: dict) -> dict:
    return {f["fieldname"]: f for f in definition["fields"]}


class DocTypeTests(unittest.TestCase):
    def test_both_doctypes_are_company_scoped_and_registered(self):
        for name, folder in (("Sales Extension Token", "sales_extension_token"), ("Sales Capture Receipt", "sales_capture_receipt")):
            definition = load(folder)
            self.assertEqual(definition["name"], name)
            self.assertIn(name, constants.COMPANY_DOCTYPES)
            company = fields(definition)["company"]
            self.assertEqual((company["fieldtype"], company["options"], company["reqd"]), ("Link", "Company", 1))
            self.assertFalse(company.get("unique"))
            for part in ("__init__.py", f"{folder}.py"):
                self.assertTrue((DOCTYPES / folder / part).exists(), part)

    def test_nobody_can_create_change_or_delete_these_records_from_the_desk(self):
        for folder in ("sales_extension_token", "sales_capture_receipt"):
            for rule in load(folder)["permissions"]:
                for right in ("create", "write", "delete", "submit", "share", "import"):
                    self.assertFalse(rule.get(right), (folder, rule["role"], right))
                self.assertNotEqual(rule["role"], "Reckon Sales Agent User", "ordinary users must not read other people's tokens")

    def test_the_secret_hash_is_hidden_and_behind_a_permission_level_nobody_holds(self):
        definition = load("sales_extension_token")
        secret = fields(definition)["secret_hash"]
        self.assertEqual((secret["hidden"], secret["permlevel"], secret["read_only"]), (1, 1, 1))
        self.assertFalse([r for r in definition["permissions"] if r.get("permlevel")])
        self.assertNotIn("secret", " ".join(f["fieldname"] for f in definition["fields"] if f["fieldname"] != "secret_hash"
                                           and f["fieldtype"] != "Section Break"))

    def test_token_names_are_the_public_id_and_receipts_a_hash(self):
        self.assertEqual(load("sales_extension_token")["autoname"], "field:token_id")
        self.assertEqual(load("sales_capture_receipt")["autoname"], "field:receipt_key")

    def test_the_feature_is_off_by_default_and_the_key_is_a_password_field(self):
        settings = fields(load("sales_agent_settings"))
        self.assertEqual((settings["leadcapture_enabled"]["fieldtype"], settings["leadcapture_enabled"]["default"]), ("Check", "0"))
        self.assertEqual(settings["leadcapture_places_key"]["fieldtype"], "Password")
        order = load("sales_agent_settings")["field_order"]
        for name in ("leadcapture_section", "leadcapture_enabled", "leadcapture_places_key"):
            self.assertEqual(order.count(name), 1)

    def test_the_prospect_has_the_capture_fields_read_only(self):
        prospect = fields(load("sales_prospect"))
        self.assertEqual(prospect["capture_method"]["options"].split("\n"), ["", "reference", "manual"])
        self.assertEqual(prospect["captured_by"]["options"], "User")
        self.assertEqual(prospect["captured_at"]["fieldtype"], "Datetime")
        for name in ("capture_method", "captured_by", "captured_at"):
            self.assertEqual(prospect[name]["read_only"], 1)
            self.assertEqual(load("sales_prospect")["field_order"].count(name), 1)

    def test_bangla_names_exist(self):
        with open(ROOT / "translations" / "bn.csv", encoding="utf-8", newline="") as handle:
            names = {row[0] for row in csv.reader(handle) if row}
        self.assertTrue({"Sales Extension Token", "Sales Capture Receipt"} <= names)


class ApiSourceGuards(unittest.TestCase):
    """Static checks that keep the cookie-ignoring rule from being undone by a later edit."""

    def setUp(self):
        self.api = (ROOT / "api_v1_leadcapture.py").read_text(encoding="utf-8")
        self.service = (ROOT / "leadcapture" / "service.py").read_text(encoding="utf-8")

    def test_extension_functions_are_guest_allowed_and_desk_functions_are_not(self):
        guest = set(re.findall(r"allow_guest=True[^\n]*\)\ndef (\w+)\(", self.api))
        self.assertEqual(guest, {"me", "lookup", "resolve", "capture", "lists", "consent_wording"})
        desk = set(re.findall(r"@frappe\.whitelist\(methods=\[[^\]]*\]\)\ndef (\w+)\(", self.api))
        self.assertEqual(desk, {"status", "issue_token", "list_tokens", "revoke_token", "revoke_all"})

    def test_extension_code_never_reads_the_session_user_or_a_company_from_the_request(self):
        for text in (self.service,):
            body = text.split("# --------------------------------------------------------------------------- Desk functions")[0]
            self.assertNotIn("session.user", body.replace("previous = frappe.session.user", ""))
            self.assertNotIn("form_dict", body)
            self.assertNotIn('body.get("company")', body)
        guest_part = self.api.split("# --------------------------------------------------------------------------- Desk functions")[0]
        self.assertNotIn("session.user", guest_part)
        self.assertNotIn("form_dict", guest_part)
        self.assertNotIn("current_company", guest_part)

    def test_the_token_is_never_logged(self):
        for text in (self.api, self.service):
            for call in re.findall(r"log_error\([^)]*\)", text):
                self.assertNotIn("Authorization", call)
                self.assertNotIn("token", call.replace("title=", "").split("Save to Reckon")[-1].lower().replace("request failed", ""))


if __name__ == "__main__":
    unittest.main()


class ApiSurfaceChecks(unittest.TestCase):
    """What test_security_api_surface checks for the other api_v1 modules, for this one (which that test skips because it has
    guest functions by design)."""

    def setUp(self):
        import ast
        self.tree = ast.parse((ROOT / "api_v1_leadcapture.py").read_text(encoding="utf-8"))
        self.functions = {n.name: n for n in self.tree.body if hasattr(n, "decorator_list")
                          and any("whitelist" in ast.unparse(d) for d in n.decorator_list)}

    def test_no_function_takes_a_company_or_tenant(self):
        for name, node in self.functions.items():
            params = {a.arg for a in node.args.args + node.args.kwonlyargs}
            self.assertFalse(params & {"company", "tenant", "tenant_id", "company_name"}, name)

    def test_every_desk_function_resolves_the_company_and_checks_the_role_through_desk(self):
        import ast
        for name in ("status", "issue_token", "list_tokens", "revoke_token", "revoke_all"):
            calls = {ast.unparse(c.func) for c in ast.walk(self.functions[name]) if isinstance(c, ast.Call)}
            self.assertIn("_desk", calls, name)
        desk = ast.unparse(next(n for n in self.tree.body if getattr(n, "name", "") == "_desk"))
        self.assertIn("current_company()", desk)
        self.assertIn("may_use", desk)
        self.assertIn("assert_entitled", desk)

    def test_methods_are_named_and_state_changes_are_post(self):
        import ast
        for name, node in self.functions.items():
            text = " ".join(ast.unparse(d) for d in node.decorator_list)
            self.assertIn("methods=", text, name)
        for name in ("issue_token", "revoke_token", "revoke_all"):
            self.assertIn("['POST']", ast.unparse(self.functions[name].decorator_list[0]), name)
        for name in ("status", "list_tokens"):
            self.assertIn("['GET']", ast.unparse(self.functions[name].decorator_list[0]), name)
