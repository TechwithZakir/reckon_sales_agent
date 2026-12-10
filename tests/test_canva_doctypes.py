import json
import py_compile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1] / "reckon_sales_agent"
DOCTYPES = ROOT / "reckon_sales_agent" / "doctype"


def load(folder):
    return json.loads((DOCTYPES / folder / f"{folder}.json").read_text(encoding="utf-8"))


class CanvaDocTypeTests(unittest.TestCase):
    def test_shape_and_controllers(self):
        for folder, title in (("canva_connection", "Canva Connection"), ("canva_design", "Canva Design")):
            doc = load(folder)
            self.assertEqual((doc["name"], doc["module"]), (title, "Reckon Sales Agent"))
            names = [f["fieldname"] for f in doc["fields"]]
            self.assertEqual(names, doc["field_order"])
            self.assertEqual(len(names), len(set(names)))
            py_compile.compile(str(DOCTYPES / folder / f"{folder}.py"), doraise=True)
            company = next(f for f in doc["fields"] if f["fieldname"] == "company")
            self.assertEqual((company["fieldtype"], company["options"], company["reqd"]), ("Link", "Company", 1))

    def test_unique_company_only_on_the_connection(self):
        conn = {f["fieldname"]: f for f in load("canva_connection")["fields"]}
        design = {f["fieldname"]: f for f in load("canva_design")["fields"]}
        self.assertEqual(conn["company"].get("unique"), 1)
        self.assertEqual(load("canva_connection")["autoname"], "field:company")
        self.assertFalse(design["company"].get("unique"))
        self.assertTrue(all(not f.get("unique") for f in design.values()))

    def test_tokens_are_encrypted_password_fields_at_permlevel_one(self):
        fields = {f["fieldname"]: f for f in load("canva_connection")["fields"]}
        for name in ("access_token", "refresh_token"):
            self.assertEqual((fields[name]["fieldtype"], fields[name]["permlevel"]), ("Password", 1))
        self.assertEqual(fields["granted_scopes"]["permlevel"], 1)

    def test_design_holds_no_secret_no_link_no_file(self):
        names = {f["fieldname"] for f in load("canva_design")["fields"]}
        self.assertTrue(names.isdisjoint({"edit_url", "view_url", "access_token", "refresh_token", "url", "file"}))
        types = {f["fieldtype"] for f in load("canva_design")["fields"]}
        self.assertTrue(types.isdisjoint({"Attach", "Attach Image", "Password", "Long Text", "Code", "JSON"}))
        status = next(f for f in load("canva_design")["fields"] if f["fieldname"] == "status")
        self.assertEqual(status["options"].split("\n"), ["open", "exporting", "exported", "failed", "expired"])

    def test_revision_has_optional_canva_link_and_state_options_match_contract(self):
        revision = {f["fieldname"]: f for f in load("media_asset_revision")["fields"]}
        self.assertEqual((revision["canva_design"]["fieldtype"], revision["canva_design"]["options"]), ("Link", "Canva Design"))
        self.assertFalse(revision["canva_design"].get("reqd"))
        state = next(f for f in load("canva_connection")["fields"] if f["fieldname"] == "state")
        self.assertEqual(state["options"].split("\n"), ["not_connected", "connected", "needs_reconnect"])

    def test_every_design_field_the_repo_writes_exists(self):
        import ast
        source = (ROOT / "media" / "canva" / "frappe_ports.py").read_text(encoding="utf-8")
        written = next(ast.literal_eval(n.value) for n in ast.parse(source).body
                       if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "DESIGN_FIELDS")
        names = {f["fieldname"] for f in load("canva_design")["fields"]}
        self.assertTrue(set(written) <= names, set(written) - names)
        # fields the services create or update through the pure code
        used = {"company", "source_asset", "source_revision", "canva_design_id", "status", "created_by", "last_export_job",
                "export_format", "export_requested_by", "export_started_at", "exported_revision", "last_error"}
        self.assertTrue(used <= names, used - names)
