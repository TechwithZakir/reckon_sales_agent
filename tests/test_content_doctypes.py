"""Content DocTypes, the status machine tables and the frozen contract document stay in step (no bench)."""
import json
import py_compile
import re
import unittest
from pathlib import Path

from reckon_sales_agent.content_studio import channel_rules as cr
from reckon_sales_agent.content_studio import workflow as wf

ROOT = Path(__file__).parents[1]
APP = ROOT / "reckon_sales_agent"
DOCTYPES = APP / "reckon_sales_agent" / "doctype"
NAMES = {"content_idea": "Content Idea", "content_item": "Content Item", "content_variant": "Content Variant",
         "content_template": "Content Template", "content_hashtag_set": "Content Hashtag Set"}
FORBIDDEN = {"Attach", "Attach Image", "Signature", "Geolocation"}


def load(folder):
    return json.loads((DOCTYPES / folder / f"{folder}.json").read_text(encoding="utf-8"))


def options(doc, field):
    return next(f for f in doc["fields"] if f["fieldname"] == field)["options"].split("\n")


class DocTypeTests(unittest.TestCase):
    def test_shape_company_and_controllers(self):
        for folder, title in NAMES.items():
            doc = load(folder)
            self.assertEqual((doc["name"], doc["module"]), (title, "Reckon Sales Agent"))
            fields = {f["fieldname"]: f for f in doc["fields"]}
            company = fields["company"]
            self.assertEqual((company["fieldtype"], company["options"], company.get("reqd")), ("Link", "Company", 1), folder)
            self.assertFalse(any(f.get("unique") for f in doc["fields"]), f"{folder}: no unique fields (company must not be unique)")
            self.assertEqual(list(fields), doc["field_order"])
            self.assertFalse({f["fieldtype"] for f in doc["fields"]} & FORBIDDEN, folder)
            for p in ("__init__.py", f"{folder}.py"):
                py_compile.compile(str(DOCTYPES / folder / p), doraise=True)

    def test_permissions_are_read_only_for_company_roles(self):
        for folder in NAMES:
            by = {p["role"]: p for p in load(folder)["permissions"]}
            for role in ("Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User"):
                self.assertEqual({k for k in by[role] if k != "role"}, {"read", "report"}, (folder, role))
            self.assertEqual(set(by) - {"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User"},
                             {"System Manager", "Reckon Vendor Superuser"})

    def test_select_options_list_every_status_and_channel(self):
        item, variant = load("content_item"), load("content_variant")
        self.assertEqual(options(item, "status"), list(wf.ITEM_STATUSES))
        self.assertEqual(options(variant, "status"), list(wf.VARIANT_STATUSES))
        self.assertEqual(options(variant, "channel"), list(cr.CHANNELS))
        self.assertEqual(options(load("content_hashtag_set"), "channel"), ["", *cr.CHANNELS])
        self.assertEqual(options(load("content_idea"), "status"), list(wf.IDEA_STATUSES))
        self.assertEqual(options(load("content_idea"), "source"), list(wf.IDEA_SOURCES))
        self.assertEqual(options(load("content_template"), "kind"), list(wf.TEMPLATE_KINDS))
        self.assertEqual(options(item, "language"), list(wf.LANGUAGES))

    def test_every_field_the_service_writes_exists_on_the_doctype(self):
        from content_world import ContentWorld

        from reckon_sales_agent.content_studio import library, plan, templates
        from reckon_sales_agent.content_studio.ports import Idea

        w = ContentWorld()
        self.addCleanup(w.cleanup)
        name = w.approved_item(variants=[w.fb_post(media=True), {"channel": "x", "caption": "hi"}])
        w.svc.request_media("acme", "usr@acme", name, "image", confirm=True)
        w.svc.publish_now("acme", "mgr@acme", name)
        w.run_all()
        w.svc.get_item("acme", "mgr@acme", name)
        idea = plan.save_ideas(w.deps, "acme", "usr@acme", [Idea("A", suggested_channels=("x",))])[0]
        w.svc.create_item("acme", "usr@acme", "from idea", idea=idea, template=templates.save_template(
            w.deps, "acme", "usr@acme", "T", "caption", "b")["id"])
        templates.save_hashtag_set(w.deps, "acme", "usr@acme", "H", "a")
        library.library(w.deps, "acme", "usr@acme")
        kinds = {"item": "content_item", "variant": "content_variant", "idea": "content_idea", "template": "content_template",
                 "hashtags": "content_hashtag_set"}
        for kind, folder in kinds.items():
            known = {f["fieldname"] for f in load(folder)["fields"]} | {"name", "creation", "modified", "created_by"}
            used = {key for row in w.repo_c.rows[kind].values() for key in row}
            self.assertEqual(used - known, set(), kind)
            self.assertTrue(w.repo_c.rows[kind], kind)

    def test_state_machine_tables_cover_every_status(self):
        self.assertEqual(set(wf.ITEM_TRANSITIONS), set(wf.ITEM_STATUSES))
        for targets in wf.ITEM_TRANSITIONS.values():
            self.assertLessEqual(targets, set(wf.ITEM_STATUSES))
        self.assertEqual(wf.ITEM_TRANSITIONS["Published"], frozenset())
        self.assertEqual(wf.ITEM_TRANSITIONS["Cancelled"], frozenset())
        self.assertTrue(wf.can_move_item("Approved", "Draft"))
        self.assertFalse(wf.can_move_item("Published", "Draft"))
        self.assertFalse(wf.can_move_item("Draft", "Published"))

    def test_derived_status(self):
        d = wf.derive_item_status
        self.assertEqual(d("Approved", ["Scheduled", "Scheduled"]), "Scheduled")
        self.assertEqual(d("Scheduled", ["Published", "Publishing"]), "Publishing")
        self.assertEqual(d("Scheduled", ["Published", "Published"]), "Published")
        self.assertEqual(d("Scheduled", ["Published", "Failed"]), "Partly Published")
        self.assertEqual(d("Scheduled", ["Failed", "Failed"]), "Failed")
        self.assertEqual(d("Scheduled", ["Cancelled", "Cancelled"]), "Cancelled")
        self.assertEqual(d("Scheduled", ["Published", "Scheduled"]), "Scheduled")
        self.assertEqual(d("Draft", ["Draft"]), "Draft")


class ControllerSourceTests(unittest.TestCase):
    def test_controllers_resolve_the_company_on_the_server_and_check_links(self):
        for folder in NAMES:
            src = (DOCTYPES / folder / f"{folder}.py").read_text("utf-8")
            self.assertIn("resolve_company", src, folder)
        self.assertIn("same_company", (DOCTYPES / "content_item" / "content_item.py").read_text("utf-8"))
        self.assertIn("same_company", (DOCTYPES / "content_variant" / "content_variant.py").read_text("utf-8"))


class ContractDocumentTests(unittest.TestCase):
    DOC = (ROOT / "docs" / "content-agent" / "contracts.md").read_text("utf-8")

    def test_every_endpoint_is_in_the_contract_and_the_other_way_round(self):
        src = (APP / "api_v1_content.py").read_text("utf-8")
        endpoints = set(re.findall(r"@frappe\.whitelist\([^)]*\)\n(?:@[^\n]+\n)*def (\w+)\(", src))
        documented = set(re.findall(r"^\| `(\w+)`", self.DOC, re.M))
        self.assertEqual(endpoints, documented)

    def test_channels_statuses_and_error_codes_in_the_contract_match_the_code(self):
        for channel in cr.CHANNELS:
            self.assertIn(f"`{channel}`", self.DOC)
        for status in wf.ITEM_STATUSES:
            self.assertIn(f"`{status}`", self.DOC)
        codes = set(re.findall(r'code="(content_\w+)"|"(content_\w+)"', "".join(
            (ROOT / "reckon_sales_agent" / "content_studio" / f).read_text("utf-8")
            for f in ("items.py", "workflow.py", "calendar.py", "channel_rules.py", "publishing_bridge.py", "plan.py", "templates.py", "library.py"))))
        used = {a or b for a, b in codes}
        documented = set(re.findall(r"`(content_\w+)`", self.DOC))
        self.assertLessEqual(used, documented, f"codes missing from the contract: {sorted(used - documented)}")


if __name__ == "__main__":
    unittest.main()
