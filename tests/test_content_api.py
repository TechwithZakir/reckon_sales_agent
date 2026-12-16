"""Social Content API: methods, roles, Company scoping, plain errors, rate limits, no secrets (no bench)."""
import inspect
import json
import re
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from canva_fakes import MANAGER, NOBODY, USER, FrappeThrow, frappe_stub
from content_world import ContentWorld

SRC = Path(__file__).parents[1] / "reckon_sales_agent" / "api_v1_content.py"
GETS = ("hub_summary", "channel_rules", "list_ideas", "list_items", "get_item", "calendar", "library", "get_media_request")
POSTS = ("create_item", "update_item", "attach_media", "request_media", "submit_for_approval", "reject_item", "approve_item",
         "schedule_item", "publish_now", "reschedule", "cancel_item", "duplicate_item", "mark_posted", "save_template",
         "save_hashtag_set", "delete_library_entry", "create_idea", "set_idea_status", "update_idea",
         "copy_library_entry", "retry_media_request", "close_media_request")
MANAGER_ONLY = ("reject_item", "approve_item", "schedule_item", "publish_now", "mark_posted", "delete_library_entry")


@contextmanager
def content_api(world, roles=USER, company="acme", user="usr@acme"):
    state = {"roles": set(roles)}
    stubs = frappe_stub(state)
    frappe = stubs["frappe"]
    frappe.db = SimpleNamespace(commit=lambda: state.__setitem__("commits", state.get("commits", 0) + 1))
    frappe.local = SimpleNamespace(response={})
    frappe.conf = {}
    with patch.dict(sys.modules, stubs):
        sys.modules.pop("reckon_sales_agent.api_v1_content", None)
        import reckon_sales_agent.api_v1_content as mod

        frappe.session.user = user
        with patch.object(mod, "default_content_service", lambda: world.svc), patch.object(mod, "_company", lambda: company):
            yield mod, state, frappe
    sys.modules.pop("reckon_sales_agent.api_v1_content", None)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.w = ContentWorld()
        self.addCleanup(self.w.cleanup)

    def fails(self, fn, *a, **k):
        with self.assertRaises(FrappeThrow) as ctx:
            fn(*a, **k)
        return ctx.exception

    def test_methods_rate_limits_and_no_company_argument(self):
        with content_api(self.w) as (mod, _, _):
            for name in GETS:
                self.assertEqual(getattr(mod, name)._whitelist.get("methods"), ["GET"], name)
            for name in POSTS:
                self.assertEqual(getattr(mod, name)._whitelist.get("methods"), ["POST"], name)
                self.assertTrue(hasattr(getattr(mod, name), "_rate"), name)
            for name in GETS + POSTS:
                self.assertFalse({"company", "tenant", "tenant_id"} & set(inspect.signature(getattr(mod, name)).parameters), name)
            self.assertEqual(mod.approve_item._rate, (30, 3600))
            self.assertEqual(mod.schedule_item._rate, (30, 3600))
            self.assertEqual(mod.request_media._rate, (30, 3600))

    def test_every_endpoint_is_covered_by_these_tests(self):
        with content_api(self.w) as (mod, _, _):
            public = {n for n, f in inspect.getmembers(mod, inspect.isfunction) if hasattr(f, "_whitelist")}
            self.assertEqual(public, set(GETS) | set(POSTS))

    def test_people_without_a_sales_agent_role_are_refused_before_anything_runs(self):
        name = self.w.approved_item()
        calls = {"get_item": (name,), "list_items": (), "hub_summary": (), "channel_rules": (), "list_ideas": (),
                 "library": (), "calendar": ("2027-01-01", "2027-01-31"), "create_item": ("x",), "approve_item": (name, 1)}
        with content_api(self.w, roles=NOBODY) as (mod, _, _):
            for fn, args in calls.items():
                err = self.fails(getattr(mod, fn), *args)
                self.assertIs(err.exc, mod.frappe.PermissionError, fn)
        self.assertEqual(self.w.svc.list_items("acme", "usr@acme")["total"], 1)

    def test_writers_cannot_use_the_manager_endpoints(self):
        name = self.w.approved_item()
        args = {"reject_item": (name,), "approve_item": (name, 1), "schedule_item": (name, "2027-02-01T10:00:00Z"),
                "publish_now": (name,), "mark_posted": (name, "x"), "delete_library_entry": ("template", "x")}
        with content_api(self.w, roles=USER) as (mod, _, _):
            for fn in MANAGER_ONLY:
                err = self.fails(getattr(mod, fn), *args[fn])
                self.assertIs(err.exc, mod.frappe.PermissionError, fn)
                self.assertIn("manager", err.message)
        self.assertEqual(self.w.pubs.rows, {})

    def test_the_whole_flow_through_the_api_with_json_text_arguments(self):
        variants = json.dumps([{"channel": "facebook", "account": "acme-fb", "caption": "Hello Eid", "hashtags": ["#eid"]}])
        with content_api(self.w, roles=USER) as (mod, state, _):
            view = mod.create_item("Eid", variants=variants, planned_at="2027-01-20T10:00:00")
            self.assertEqual((view["status"], view["planned_at"]), ("Draft", "2027-01-20T04:00:00Z"))
            mod.submit_for_approval(view["name"])
        with content_api(self.w, roles=MANAGER, user="mgr@acme") as (mod, state, _):
            approved = mod.approve_item(view["name"], 1, comment="ok")
            self.assertEqual(approved["status"], "Approved")
            scheduled = mod.schedule_item(view["name"], "2027-01-25T10:00:00+06:00")
            self.assertEqual((scheduled["status"], scheduled["variants"][0]["scheduled_for"]), ("Scheduled", "2027-01-25T04:00:00Z"))
            moved = mod.reschedule(view["name"], "2027-01-26T10:00:00Z")
            self.assertEqual(moved["variants"][0]["scheduled_for"], "2027-01-26T10:00:00Z")
            self.assertGreaterEqual(state["commits"], 3)
            self.assertEqual(mod.get_item(view["name"])["status"], "Scheduled")
            self.assertEqual(mod.list_items(status="Scheduled", channel="facebook", q="eid")["total"], 1)
            cal = mod.calendar("2027-01-01", "2027-02-15")
            self.assertEqual(len(cal["entries"]), 1)
            self.assertEqual(mod.cancel_item(view["name"])["status"], "Cancelled")

    def test_errors_are_plain_and_carry_a_code_for_the_screen(self):
        name = self.w.svc.create_item("acme", "usr@acme", "x", variants=[self.w.fb_post()])["name"]
        self.w.svc.submit_for_approval("acme", "usr@acme", name)
        with content_api(self.w, roles=MANAGER, user="mgr@acme") as (mod, _, frappe):
            err = self.fails(mod.approve_item, name, 9)
            self.assertIs(err.exc, frappe.ValidationError)
            self.assertIn("changed after you opened it", err.message)
            self.assertEqual(frappe.local.response["content_error_code"], "content_revision_changed")
            self.assertNotRegex(err.message, r"Traceback|content_|Error|\{")
            self.fails(mod.list_items, status="Sleeping")
            self.fails(mod.list_items, channel="myspace")
            self.fails(mod.attach_media, name, "A", "x")
            self.fails(mod.list_items, page="abc")

    def test_another_company_gets_a_not_found(self):
        name = self.w.approved_item()
        with content_api(self.w, roles=MANAGER, company="beta", user="mgr@beta") as (mod, _, frappe):
            for fn, args in ((mod.get_item, (name,)), (mod.cancel_item, (name,)), (mod.publish_now, (name,)),
                             (mod.duplicate_item, (name,)), (mod.approve_item, (name, 1))):
                err = self.fails(fn, *args)
                self.assertIs(err.exc, frappe.PermissionError)
                self.assertNotIn("acme", err.message)
            self.assertEqual(mod.list_items()["total"], 0)

    def test_page_size_is_capped(self):
        with content_api(self.w) as (mod, _, _):
            self.assertEqual(mod.list_items(page_size=5000)["page_size"], 100)
            self.assertEqual(mod.library(page_size=0)["page_size"], 25)

    def test_channel_rules_endpoint_lists_every_channel(self):
        with content_api(self.w) as (mod, _, _):
            rules = mod.channel_rules()["channels"]
            self.assertEqual([r["channel"] for r in rules][:3], ["facebook", "instagram", "linkedin"])
            self.assertEqual(len(rules), 9)
            self.assertNotIn("account_platform", rules[0])

    def test_library_and_templates_through_the_api(self):
        with content_api(self.w) as (mod, _, _):
            saved = mod.save_template("Greeting", "caption", "Hello {name}", channels='["facebook"]', tags="a, b")
            tags = mod.save_hashtag_set("Eid", "eid sale")
            self.assertEqual(saved["channels"], ["facebook"])
            self.assertEqual(mod.library(kind="hashtag_set")["items"][0]["tags"], ["#eid", "#sale"])
            copied = mod.copy_library_entry("hashtag_set", tags["id"])
            self.assertEqual(copied["title"], "Copy of Eid")
            with self.assertRaises(FrappeThrow):                       # a writer cannot delete a shared entry
                mod.delete_library_entry("hashtag_set", tags["id"])
            idea = mod.create_idea("Idea", suggested_channels='["x"]')
            self.assertEqual(mod.set_idea_status(idea["name"], "Dismissed")["status"], "Dismissed")
            self.assertEqual(mod.list_ideas(status="Dismissed")["total"], 1)
        with content_api(self.w, roles=MANAGER, user="mgr@acme") as (mod, _, _):
            self.assertEqual(mod.delete_library_entry("hashtag_set", tags["id"]), {"ok": True})

    def test_replies_never_hold_a_secret_a_drive_id_or_a_link_to_a_file(self):
        picture = self.w.picture()
        with content_api(self.w) as (mod, _, _):
            view = mod.create_item("Pic", variants=json.dumps([{"channel": "facebook", "account": "acme-fb", "caption": "x",
                                                                "media": [picture]}]))
            text = json.dumps([view, mod.library(kind="media"), mod.hub_summary()]).lower()
        for word in ("drive_file_id", "access_token", "refresh_token", "webcontentlink", "signed", "password"):
            self.assertNotIn(word, text)
        self.assertNotRegex(text, r"https?://(?!example)")

    def test_the_module_never_touches_secrets(self):
        src = SRC.read_text("utf-8")
        self.assertIsNone(re.search(r"access_token|refresh_token|get_password|drive_file_id", src))
        self.assertNotIn("frappe.db.sql", src)
        self.assertNotIn("ignore_permissions", src)


if __name__ == "__main__":
    unittest.main()
