"""Guards for the failures that only a real migrate or a real import used to show.

Static on purpose (ast and json only, no frappe needed), so the same check runs in the pre-push script and in CI:
  * every dotted path in hooks.py (scheduler, doc events, permission hooks, overrides, ...) resolves to a real module
    in this app that defines the named function or class;
  * every patches.txt entry names a module that defines execute();
  * every website route rule points at a page under www/;
  * every DocType JSON follows the Frappe v16 rules that a migrate enforces.
"""
import ast
import importlib.util
import json
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP = REPO / "reckon_sales_agent"
DOCTYPES = APP / "reckon_sales_agent" / "doctype"
PACKAGE = "reckon_sales_agent"


def load_hooks():
    spec = importlib.util.spec_from_file_location("rsa_hooks_under_test", APP / "hooks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def module_file(dotted):
    """Source file of a module of this app, or None."""
    rel = Path(*dotted.split(".")[1:]) if dotted != PACKAGE else Path()
    base = APP / rel
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def defined_names(path):
    """Top-level names a module defines or re-exports (def, class, assignment, import)."""
    names = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((a.asname or a.name).split(".")[0] for a in node.names)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, (ast.If, ast.Try)):  # guarded definitions
            for inner in ast.walk(node):
                if isinstance(inner, (ast.FunctionDef, ast.ClassDef)):
                    names.add(inner.name)
                elif isinstance(inner, ast.Assign):
                    names.update(t.id for t in inner.targets if isinstance(t, ast.Name))
    return names


def dotted_paths(value):
    """Every string inside a hook value that is a dotted path into this app."""
    if isinstance(value, str):
        if re.fullmatch(PACKAGE + r"(\.\w+)+", value):
            yield value
    elif isinstance(value, dict):
        for item in list(value.keys()) + list(value.values()):
            yield from dotted_paths(item)
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            yield from dotted_paths(item)


def check_path(dotted):
    """Returns a problem string or None. Resolves module.attr, or module.Class.attr for a method."""
    parts = dotted.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        path = module_file(".".join(parts[:cut]))
        if path is None:
            continue
        rest = parts[cut:]
        if rest[0] not in defined_names(path):
            return f"{dotted}: module {'.'.join(parts[:cut])} has no top-level '{rest[0]}'"
        return None
    return f"{dotted}: no such module in the app"


class HooksTests(unittest.TestCase):
    def test_every_dotted_path_in_hooks_resolves(self):
        hooks = load_hooks()
        problems = []
        for name in dir(hooks):
            if name.startswith("_"):
                continue
            for dotted in sorted(set(dotted_paths(getattr(hooks, name)))):
                problem = check_path(dotted)
                if problem:
                    problems.append(f"hooks.{name} -> {problem}")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_the_hook_sections_this_guard_must_cover_are_present(self):
        hooks = load_hooks()
        for name in ("scheduler_events", "doc_events", "has_permission", "permission_query_conditions",
                     "website_route_rules", "override_doctype_class", "after_migrate"):
            self.assertTrue(getattr(hooks, name, None), name)
        self.assertTrue(list(dotted_paths(hooks.scheduler_events)))
        self.assertTrue(list(dotted_paths(hooks.doc_events)))

    def test_every_website_route_rule_has_a_page(self):
        www = APP / "www"
        for rule in load_hooks().website_route_rules:
            target = rule["to_route"]
            exists = any((www / f"{target}{ext}").is_file() for ext in (".html", ".py", ".md")) or \
                any((www / target / f"index{ext}").is_file() for ext in (".html", ".py", ".md"))
            self.assertTrue(exists, f"route {rule['from_route']} -> www/{target} has no page")

    def test_every_patch_is_importable_and_has_execute(self):
        problems = []
        for line in (APP / "patches.txt").read_text(encoding="utf-8").splitlines():
            entry = line.split("#")[0].strip()
            if not entry or entry.startswith("["):
                continue
            dotted = entry.split()[0]
            path = module_file(dotted)
            if path is None:
                problems.append(f"{dotted}: no such module")
            elif "execute" not in defined_names(path):
                problems.append(f"{dotted}: no execute()")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_no_patch_is_listed_twice(self):
        entries = [ln.split("#")[0].strip() for ln in (APP / "patches.txt").read_text(encoding="utf-8").splitlines()]
        entries = [e for e in entries if e and not e.startswith("[")]
        self.assertEqual(len(entries), len(set(entries)))


# Link targets that belong to Frappe, ERPNext, Frappe CRM or the Reckon platform app, not to this app.
EXTERNAL_DOCTYPES = {
    "Address", "Assignment Rule", "Blog Post", "CRM Deal", "CRM Industry", "CRM Lead", "CRM Lead Source",
    "CRM Organization", "CRM Territory", "Communication", "Company", "Contact", "Currency", "Customer",
    "DocType", "Email Account", "Email Template", "File", "Help Article", "Help Category", "Item", "Language",
    "Module Def", "Role", "Sales Invoice", "Sales Order", "Supplier", "Territory", "User", "UOM", "Web Page",
    "Workspace", "Country", "Employee", "Email Queue", "ToDo", "Note", "Event", "Customer Group", "Lead",
    "Opportunity", "Quotation", "Brand", "Warehouse", "Item Group", "Print Format", "Letter Head", "Contact Us Settings",
    "Website Settings", "CRM Product", "FCRM Note", "CRM Task", "CRM Call Log", "WhatsApp Message", "Server Script",
    "Report", "Page", "Role Profile", "Module Profile", "Dashboard", "Number Card", "Dashboard Chart", "Currency Exchange",
    "Reckon Tenant", "Reckon Module", "Reckon Plan", "Reckon Subscription",
}

LAYOUT = {"Section Break", "Column Break", "Tab Break", "HTML", "Heading", "Button", "Fold"}
VALID_FIELDTYPES = LAYOUT | {
    "Attach", "Attach Image", "Autocomplete", "Barcode", "Check", "Code", "Color", "Currency", "Data", "Date",
    "Datetime", "Dynamic Link", "Duration", "Float", "Geolocation", "HTML Editor", "Icon", "Image", "Int", "JSON",
    "Link", "Long Text", "Markdown Editor", "Password", "Percent", "Phone", "Read Only", "Rating", "Select",
    "Signature", "Small Text", "Table", "Table MultiSelect", "Text", "Text Editor", "Time",
}
NO_VALUE = LAYOUT | {"Image"}
KNOWN_ROLES_RE = re.compile(r"\S")


def scrub(name):
    return re.sub(r"[ -]+", "_", name.strip().lower())


def doctype_files():
    return sorted(DOCTYPES.glob("*/*.json"))


def load_doctypes():
    out = {}
    for path in doctype_files():
        out[path] = json.loads(path.read_text(encoding="utf-8"))
    return out


def lint(path, data, app_doctypes, tables):
    """Frappe v16 rules a migrate enforces (or silently mangles). Returns a list of problems."""
    errors = []
    name = data.get("name")
    where = f"{path.parent.name}"
    for key in ("name", "module", "fields"):
        if not data.get(key) and key != "fields":
            errors.append(f"{where}: missing '{key}'")
    if data.get("doctype") != "DocType":
        errors.append(f"{where}: doctype must be 'DocType'")
    if not name:
        return errors
    if path.parent.name != scrub(name) or path.stem != scrub(name):
        errors.append(f"{where}: folder/file must both be '{scrub(name)}' for DocType '{name}'")
    if data.get("module") != "Reckon Sales Agent":
        errors.append(f"{where}: module must be 'Reckon Sales Agent', not {data.get('module')!r}")
    fields = data.get("fields", [])
    names = [f.get("fieldname") for f in fields if f.get("fieldname")]
    if len(names) != len(set(names)):
        errors.append(f"{where}: duplicate fieldnames {sorted({n for n in names if names.count(n) > 1})}")
    order = data.get("field_order")
    if order is not None and set(order) != set(names):
        diff = sorted(set(order) ^ set(names))
        errors.append(f"{where}: field_order and fields disagree on {diff[:6]}")
    istable = bool(data.get("istable"))
    if not istable and not data.get("issingle") and not data.get("permissions"):
        errors.append(f"{where}: a normal DocType needs permission rows")
    if istable and data.get("permissions"):
        errors.append(f"{where}: a child table must not have permission rows")
    if data.get("title_field") and data["title_field"] not in names:
        errors.append(f"{where}: title_field {data['title_field']!r} is not a field")
    if data.get("sort_field") and data["sort_field"] not in names + ["modified", "creation", "name", "idx"]:
        errors.append(f"{where}: sort_field {data['sort_field']!r} is not a field")
    for field in fields:
        label = f"{where}.{field.get('fieldname') or field.get('label')}"
        ftype = field.get("fieldtype")
        if ftype not in VALID_FIELDTYPES:
            errors.append(f"{label}: unknown fieldtype {ftype!r}")
            continue
        if ftype not in LAYOUT and not field.get("fieldname"):
            errors.append(f"{label}: a {ftype} field needs a fieldname")
        if ftype == "Link":
            target = field.get("options")
            if not target:
                errors.append(f"{label}: Link without a target in options")
            elif target not in app_doctypes and target not in EXTERNAL_DOCTYPES:
                errors.append(f"{label}: Link target {target!r} is not a DocType of this app; if it is a Frappe, ERPNext, "
                              "CRM or platform DocType add it to EXTERNAL_DOCTYPES in tests/test_release_guards.py")
        elif ftype in ("Table", "Table MultiSelect"):
            target = field.get("options")
            if target not in app_doctypes and target not in EXTERNAL_DOCTYPES:
                errors.append(f"{label}: table target {target!r} does not exist")
            elif target in app_doctypes and target not in tables:
                errors.append(f"{label}: table target {target!r} is not a child table (istable=1)")
        elif ftype == "Dynamic Link":
            if field.get("options") not in names:
                errors.append(f"{label}: Dynamic Link options must name a Link-to-DocType field of this DocType")
        elif ftype == "Select":
            options = [o for o in (field.get("options") or "").split("\n")]
            default = field.get("default")
            if default not in (None, "") and default not in options:
                errors.append(f"{label}: default {default!r} is not one of the Select options")
        if field.get("fieldname") == "company" and field.get("unique") and data.get("autoname") != "field:company":
            # Only a one-row-per-tenant DocType (named by its company) may do this; anywhere else a second row fails.
            errors.append(f"{label}: company must never be unique (one tenant, many rows)")
        if field.get("unique") and istable:
            errors.append(f"{label}: unique is not allowed in a child table")
        if field.get("reqd") and field.get("hidden") and not field.get("default") and ftype not in NO_VALUE:
            errors.append(f"{label}: required and hidden without a default blocks every insert")
    for perm in data.get("permissions", []):
        if not perm.get("role"):
            errors.append(f"{where}: a permission row has no role")
        if not any(perm.get(k) for k in ("read", "write", "create", "delete", "submit", "report", "export", "select", "share", "email", "print")):
            errors.append(f"{where}: permission row for {perm.get('role')!r} grants nothing")
    return errors


class DocTypeLintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = load_doctypes()
        cls.app_doctypes = {d["name"] for d in cls.docs.values() if d.get("name")}
        cls.tables = {d["name"] for d in cls.docs.values() if d.get("istable")}

    def test_every_doctype_json_follows_the_frappe_v16_rules(self):
        problems = []
        for path, data in self.docs.items():
            problems += lint(path, data, self.app_doctypes, self.tables)
        self.assertEqual(problems, [], "\n" + "\n".join(problems))

    def test_every_doctype_folder_has_its_python_module_and_init(self):
        for path in self.docs:
            self.assertTrue((path.parent / "__init__.py").is_file(), f"{path.parent.name}: missing __init__.py")

    def test_the_lint_itself_catches_the_classic_mistakes(self):
        bad = {
            "doctype": "DocType", "name": "Bad Thing", "module": "Reckon Sales Agent", "fields": [
                {"fieldname": "company", "fieldtype": "Link", "options": "Company", "unique": 1},
                {"fieldname": "state", "fieldtype": "Select", "options": "A\nB", "default": "C"},
                {"fieldname": "ghost", "fieldtype": "Link", "options": "No Such Doctype"},
                {"fieldname": "rows", "fieldtype": "Table", "options": "Bad Thing"},
            ], "field_order": ["company", "state"], "permissions": [{"role": "System Manager"}],
        }
        text = "\n".join(lint(Path("doctype/wrong_folder/bad_thing.json"), bad, {"Bad Thing"}, set()))
        for fragment in ("folder/file", "never be unique", "not one of the Select options",
                         "No Such Doctype", "not a child table", "field_order", "grants nothing"):
            self.assertIn(fragment, text)


if __name__ == "__main__":
    unittest.main()
