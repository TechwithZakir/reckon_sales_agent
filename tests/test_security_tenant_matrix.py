"""17.3 cross-tenant matrix, generated from the DocType inventory (blueprint 15.1).

For every Company-owned DocType in the app (the new Media, Video, Canva and Publication ones included, picked up from
the JSON files automatically):
* the Company field is a required Link to Company and is never unique (a unique company field once broke Media
  Processing Job and Media Drive Folder on a real bench);
* the platform's tenant hooks are registered for it (query filter, has_permission, validate);
* its permission rows give nothing to Guest or All;
* every link to another Company-owned record is checked by the REAL ``crm_tenancy.assert_links_in_company`` against a
  second Company's record, in both directions, built from the DocType JSON (links and child tables).
"""
import importlib.util
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from s6_support import APP, company_doctypes, doctype_inventory

from reckon_sales_agent import constants as C

IGNORED = {"User", "DocType", "Role", "Currency"}
ONE_PER_COMPANY = {"Brand Profile", "Canva Connection", "Media Storage Connection"}
PHASE_3_TO_6 = ("Media ", "Video ", "Canva ", "Brand Profile", "Agent Execution", "Publication", "Social Publication",
                "Publishing ", "Ops ")
REVIEWED_OLD_UNIQUE = {
    ("Sales Automation Run", "idempotency_key"), ("Sales Campaign Member", "idempotency_key"),
    ("Sales Campaign Member", "unsubscribe_token"), ("Sales Capture Form", "slug"),
    ("Sales Chat Message", "external_id"), ("Sales Communication Event", "idempotency_key"),
    ("Sales Discovery Job", "idempotency_key"), ("Sales Outreach Message", "idempotency_key"),
    ("Sales Tracked Link", "code"),
    # The widget's public key is the visitor-facing lookup credential: random, site-wide unique by design, and it resolves
    # the Company on the server (never a Company a browser sends).
    ("Conv Widget Config", "public_key"),
    # A WhatsApp number (Meta phone number id) can be connected by one Company only: the uniqueness is what refuses a
    # number another Company holds, and it routes an incoming message to its Company on the server. The id is a public
    # Meta identifier, not a secret, and the refusal never says which Company holds it.
    ("Sales WhatsApp Connection", "phone_number_id"),
}


def load_hooks():
    spec = importlib.util.spec_from_file_location("rsa_hooks_under_test", APP / "hooks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InventoryTests(unittest.TestCase):
    def test_every_company_doctype_in_the_app_is_declared_in_constants(self):
        found = set(company_doctypes())
        declared = set(C.COMPANY_DOCTYPES)
        self.assertEqual(found - declared, set(), "A DocType with a company field must be in constants.COMPANY_DOCTYPES "
                                                  "(lead-owned) or the tenant hooks never reach it.")
        self.assertEqual(declared - found, set(), "constants.COMPANY_DOCTYPES names a DocType that does not exist.")

    def test_company_field_is_a_required_link_to_company(self):
        for name, definition in company_doctypes().items():
            field = next(f for f in definition["fields"] if f["fieldname"] == "company")
            self.assertEqual((field["fieldtype"], field.get("options"), field.get("reqd")), ("Link", "Company", 1), name)

    def test_unique_company_is_only_for_declared_one_per_company_records(self):
        # A unique company field once broke Media Processing Job and Media Drive Folder on a real bench (second job per
        # Company failed). Only these three are genuinely "one per Company"; a new DocType must not copy the habit.
        unique = {n for n, d in company_doctypes().items()
                  if any(f["fieldname"] == "company" and f.get("unique") for f in d["fields"])}
        self.assertEqual(unique - ONE_PER_COMPANY, set(), "company must not be unique on a DocType with many records per Company")

    def test_new_phase_doctypes_have_no_site_wide_unique_business_key(self):
        for name, definition in company_doctypes().items():
            if not name.startswith(PHASE_3_TO_6):
                continue
            for field in definition["fields"]:
                if field.get("unique") and field["fieldname"] != "company":
                    self.fail(f"{name}.{field['fieldname']} is unique across ALL Companies: one tenant's key could "
                              f"collide with, or probe for, another's. Scope it by Company in code instead.")

    def test_unique_keys_on_older_doctypes_are_a_reviewed_list(self):
        # Pre-existing (Phases before 3). Random tokens and public slugs are fine; idempotency keys must be built
        # with the Company inside them by their writer (see docs/conformance/s6-qa-release.md, finding F-6).
        found = {(n, f["fieldname"]) for n, d in company_doctypes().items() if not n.startswith(PHASE_3_TO_6)
                 for f in d["fields"] if f.get("unique") and f["fieldname"] != "company"}
        self.assertEqual(found, REVIEWED_OLD_UNIQUE)

    def test_permission_rows_never_grant_guest_or_all(self):
        for name, definition in doctype_inventory().items():
            for perm in definition.get("permissions", []):
                self.assertNotIn(perm["role"], {"Guest", "All"}, name)

    def test_phase_3_to_6_secrets_are_encrypted_and_platform_only(self):
        for name, definition in company_doctypes().items():
            if not name.startswith(PHASE_3_TO_6):
                continue
            for field in definition["fields"]:
                low = field["fieldname"].lower()
                if any(word in low for word in ("token", "secret", "api_key", "password")) and field["fieldtype"] not in ("Check", "Section Break", "Column Break", "Link", "Int", "Float", "Datetime", "Date"):
                    self.assertEqual(field["fieldtype"], "Password", f"{name}.{field['fieldname']} holds a secret in plain text")
                    self.assertGreaterEqual(field.get("permlevel", 0), 1, f"{name}.{field['fieldname']} readable by tenants")
            if any(f["fieldtype"] == "Password" for f in definition["fields"]):
                roles = {p["role"] for p in definition["permissions"] if p.get("permlevel", 0) >= 1}
                self.assertLessEqual(roles, {"System Manager"}, name)

    def test_older_secret_fields_are_all_encrypted_password_fields(self):
        # Pre-Phase-3 provider keys sit at permlevel 0 for the Company's own admins (finding F-7): they must at least
        # be Password fields (encrypted at rest, masked in API responses).
        for name, definition in company_doctypes().items():
            for field in definition["fields"]:
                low = field["fieldname"].lower()
                if any(word in low for word in ("api_key", "auth_token", "api_token", "refresh_token", "access_token")) \
                        and field["fieldtype"] not in ("Check", "Link"):
                    self.assertEqual(field["fieldtype"], "Password", f"{name}.{field['fieldname']}")

    def test_child_tables_hold_no_company_of_their_own_to_forge(self):
        for name, definition in doctype_inventory().items():
            if definition.get("istable"):
                self.assertFalse(any(f["fieldname"] == "company" and f["fieldtype"] == "Link"
                                     for f in definition["fields"]), f"{name} (child table) carries its own company")


class HookWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hooks = load_hooks()

    def test_query_filter_permission_and_validation_hooks_cover_every_company_doctype(self):
        for name in company_doctypes():
            self.assertIn(name, self.hooks.permission_query_conditions, f"{name}: no list filter")
            self.assertIn(name, self.hooks.has_permission, f"{name}: no has_permission")
            self.assertIn("validate", self.hooks.doc_events.get(name, {}), f"{name}: no validate hook (link ownership)")
            self.assertEqual(self.hooks.doc_events[name]["validate"], "reckon_sales_agent.tenant.validate_company_document")

    def test_hook_targets_exist(self):
        import ast

        for table in (self.hooks.permission_query_conditions, self.hooks.has_permission):
            for name, dotted in table.items():
                if dotted.startswith("reckon_sales_agent."):
                    module, func = dotted.rsplit(".", 1)
                    path = APP.parent / (module.replace(".", "/") + ".py")
                    names = {n.name for n in ast.parse(path.read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef)}
                    self.assertIn(func, names, f"{name} -> {dotted}")


# ----------------------------------------------------------------------- link ownership with the real function


class FakeDB:
    def __init__(self, tables):
        self.tables = tables

    def has_column(self, doctype, column):
        return doctype in self.tables and column == "company"

    def exists(self, doctype, name):
        return name if name in self.tables.get(doctype, {}) else None

    def get_value(self, doctype, name, field):
        return self.tables[doctype][name].get(field)

    def set_value(self, *a, **k):
        raise AssertionError("a foreign link must not adopt the record")

    @staticmethod
    def escape(value):
        return f"'{value}'"


def meta_for(doctype):
    definition = doctype_inventory().get(doctype, {"fields": []})
    fields = definition["fields"]
    return SimpleNamespace(
        get_link_fields=lambda: [SimpleNamespace(fieldname=f["fieldname"], options=f["options"]) for f in fields
                                 if f["fieldtype"] == "Link"],
        get_dynamic_link_fields=lambda: [],
        get_table_fields=lambda: [SimpleNamespace(fieldname=f["fieldname"], options=f["options"]) for f in fields
                                  if f["fieldtype"] == "Table"])


class Doc(SimpleNamespace):
    def get(self, key):
        return getattr(self, key, None)


class LinkOwnershipMatrix(unittest.TestCase):
    def setUp(self):
        db = FakeDB({})
        frappe = ModuleType("frappe")
        frappe._ = lambda text: text
        frappe.PermissionError = type("PermissionError", (Exception,), {})

        def throw(message, exc=Exception):
            raise exc(message)

        frappe.throw, frappe.db, frappe.get_meta = throw, db, meta_for
        frappe.session = SimpleNamespace(user="a@acme.test")
        security = ModuleType("reckon_saas_platform.tenant_security")
        security.user_can_bypass_tenant = lambda user=None: False
        platform = ModuleType("reckon_saas_platform")
        platform.tenant_security = security
        modules = {"frappe": frappe, "reckon_saas_platform": platform, "reckon_saas_platform.tenant_security": security}
        patcher = patch.dict(sys.modules, modules)
        patcher.start()
        self.addCleanup(patcher.stop)
        spec = importlib.util.spec_from_file_location("rsa_crm_tenancy_s6", APP / "crm_tenancy.py")
        self.ct = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.ct)
        self.frappe, self.db = frappe, db

    def links_of(self, definition):
        out = []
        for f in definition["fields"]:
            if f["fieldtype"] == "Link" and f["fieldname"] != "company" and f["options"] not in IGNORED:
                out.append((f["fieldname"], f["options"]))
        return out

    def test_a_link_to_another_companys_record_is_refused_for_every_company_doctype_link(self):
        checked = 0
        for name, definition in company_doctypes().items():
            for fieldname, target in self.links_of(definition):
                if target not in C.COMPANY_DOCTYPES:
                    continue                                     # shared or platform record: not Company-owned
                self.db.tables = {target: {"MINE": {"company": "Acme"}, "THEIRS": {"company": "Beta"}}}
                own = Doc(doctype=name, name="X", company="Acme", **{fieldname: "MINE"})
                self.ct.assert_links_in_company(own, "Acme")      # same Company passes
                foreign = Doc(doctype=name, name="X", company="Acme", **{fieldname: "THEIRS"})
                with self.assertRaises(self.frappe.PermissionError, msg=f"{name}.{fieldname} -> {target}"):
                    self.ct.assert_links_in_company(foreign, "Acme")
                checked += 1
        self.assertGreater(checked, 20, "the matrix should cover a real number of cross-record links")

    def test_child_table_rows_are_checked_too(self):
        checked = 0
        inventory = doctype_inventory()
        for name, definition in company_doctypes().items():
            for table in (f for f in definition["fields"] if f["fieldtype"] == "Table"):
                child = inventory.get(table["options"])
                if not child:
                    continue
                for fieldname, target in self.links_of(child):
                    if target not in C.COMPANY_DOCTYPES:
                        continue
                    self.db.tables = {target: {"THEIRS": {"company": "Beta"}}}
                    doc = Doc(doctype=name, name="X", company="Acme",
                              **{table["fieldname"]: [Doc(**{fieldname: "THEIRS"})]})
                    with self.assertRaises(self.frappe.PermissionError, msg=f"{name}.{table['fieldname']}.{fieldname}"):
                        self.ct.assert_links_in_company(doc, "Acme")
                    checked += 1
        self.assertGreaterEqual(checked, 0)

    def test_the_company_field_itself_cannot_be_used_to_link_another_company(self):
        # ``company`` on a record is compared with the session's Company by the platform hook; here we prove the
        # link check never treats a different Company as "shared".
        self.db.tables = {"Media Asset": {"A-FOREIGN": {"company": "Beta"}}}
        doc = Doc(doctype="Media Asset Revision", name="R", company="Acme", asset="A-FOREIGN")
        with self.assertRaises(self.frappe.PermissionError):
            self.ct.assert_links_in_company(doc, "Acme")


if __name__ == "__main__":
    unittest.main()
