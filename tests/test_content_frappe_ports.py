"""The Frappe versions of the content ports, run against a small in-memory stand-in for Frappe's database and document
API (the 'Frappe-shaped objects' check: JSON text columns, naive datetimes, filter operators, link names). No bench."""
import json
import re
import sys
import unittest
from datetime import datetime, timezone
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from content_world import ContentWorld

from reckon_sales_agent.contracts.errors import ValidationFailed

NOW = 1_800_000_000.0


class Dict(dict):
    __getattr__ = dict.get


class Store:
    def __init__(self):
        self.rows: dict[str, dict[str, dict]] = {}
        self.n = 0
        self.enqueued = []
        self.errors = []
        self.committed = 0

    def table(self, doctype):
        return self.rows.setdefault(doctype, {})


def make_frappe(store: Store):
    frappe = ModuleType("frappe")
    frappe.PermissionError = type("PermissionError", (Exception,), {})
    frappe.ValidationError = type("ValidationError", (Exception,), {})
    frappe._dict = Dict
    frappe.session = SimpleNamespace(user="mgr@acme")
    frappe.conf = {}

    def match(row, field, cond):
        value = row.get(field)
        if isinstance(cond, (list, tuple)):
            op, ref = cond[0], cond[1]
            if op == "in":
                return value in ref
            if op == "!=":
                return value != ref
            if op == "like":
                return bool(re.search(re.escape(ref.strip("%")), str(value or ""), re.I))
            if op == "between":
                return value is not None and ref[0] <= value <= ref[1]
            if op == "is":
                return bool(value)
            if op == ">=":
                return value is not None and value >= ref
            if op == "<":
                return value is not None and value < ref
            raise AssertionError(f"operator {op}")
        return value == cond

    def rows(doctype, filters=None, or_filters=None):
        out = [r for r in store.table(doctype).values() if all(match(r, k, v) for k, v in (filters or {}).items())]
        if or_filters:
            out = [r for r in out if any(match(r, f, [op, v]) for f, op, v in or_filters)]
        return out

    def get_all(doctype, filters=None, or_filters=None, fields=None, pluck=None, order_by=None, limit_start=0,
                limit_page_length=20):
        found = rows(doctype, filters, or_filters)
        if order_by:
            field, _, direction = order_by.partition(" ")
            found.sort(key=lambda r: (r.get(field) is None, r.get(field)), reverse=direction == "desc")
        if limit_page_length:
            found = found[limit_start: limit_start + limit_page_length]
        if pluck:
            return [r.get(pluck) for r in found]
        return [Dict(r) for r in found]

    class Doc:
        def __init__(self, data, share=False):
            self.__dict__["_d"] = data if share else dict(data)
            self.flags = SimpleNamespace(ignore_permissions=False)

        def __getattr__(self, key):
            return self._d.get(key)

        def update(self, values):
            self._d.update(values)

        def get(self, key):
            return self._d.get(key)

        def insert(self, ignore_permissions=False):
            doctype = self._d["doctype"]
            store.n += 1
            name = f"{doctype[:4].upper()}-{store.n:05d}"
            now = datetime(2026, 12, 14, 10, 0, 0)
            self._d.update(name=name, owner=frappe.session.user, creation=now, modified=now)
            for key, value in list(self._d.items()):
                if isinstance(value, list) and key == "targets":
                    self._d["targets"] = [Dict(t) for t in value]
            store.table(doctype)[name] = self._d
            return self

        def save(self):
            store.table(self._d["doctype"])[self._d["name"]] = self._d
            self._d["modified"] = datetime(2026, 12, 14, 11, 0, 0)

        def db_set(self, key, value=None):
            values = key if isinstance(key, dict) else {key: value}
            self._d.update(values)

        def reload(self):
            self._d.update(store.table(self._d["doctype"])[self._d["name"]])

    def get_doc(arg, name=None):
        if isinstance(arg, dict):
            return Doc(arg)
        return Doc(store.table(arg)[name], share=True)

    def db_get_value(doctype, name, fields, as_dict=False):
        row = store.table(doctype).get(name) if not isinstance(name, dict) else None
        if row is None:
            return None
        if fields == "*":
            return Dict(row)
        if isinstance(fields, str):
            return row.get(fields)
        return Dict({f: row.get(f) for f in fields}) if as_dict else [row.get(f) for f in fields]

    def set_value(doctype, name, field, value=None):
        store.table(doctype)[name].update(field if isinstance(field, dict) else {field: value})

    class Cache:
        def lock(self, key, timeout=0):
            from contextlib import nullcontext

            return nullcontext()

    frappe.get_all = get_all
    frappe.get_doc = get_doc
    frappe.cache = lambda: Cache()
    frappe.delete_doc = lambda doctype, name, **k: store.table(doctype).pop(name, None)
    frappe.enqueue = lambda *a, **k: store.enqueued.append((a, k))
    frappe.log_error = lambda **k: store.errors.append(k)
    frappe.get_meta = lambda doctype: SimpleNamespace(has_field=lambda f: True)
    frappe.db = SimpleNamespace(
        exists=lambda doctype, name: name in store.table(doctype), get_value=db_get_value, set_value=set_value,
        count=lambda doctype, filters=None: len(rows(doctype, filters)),
        commit=lambda: setattr(store, "committed", store.committed + 1), rollback=lambda: None)
    frappe.utils = SimpleNamespace(
        get_datetime=lambda v: v if isinstance(v, datetime) else datetime.fromisoformat(str(v)),
        get_system_timezone=lambda: "Asia/Dhaka", nowdate=lambda: "2026-12-14",
        escape_html=lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    return frappe


class FrappeShapedTests(unittest.TestCase):
    def setUp(self):
        self.store = Store()
        self.frappe = make_frappe(self.store)
        patcher = patch.dict(sys.modules, {"frappe": self.frappe})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("reckon_sales_agent.content_studio.frappe_ports", None)
        import reckon_sales_agent.content_studio.frappe_ports as fp

        self.fp = fp
        self.addCleanup(sys.modules.pop, "reckon_sales_agent.content_studio.frappe_ports", None)
        self.w = ContentWorld()
        self.addCleanup(self.w.cleanup)
        d = self.w.deps
        d.repo = fp.FrappeContentRepo()
        self.w.repo_c = d.repo
        from reckon_sales_agent.content_studio.items import ContentService

        self.svc = ContentService(d, lambda: NOW)
        self.w.svc = self.svc

    def test_a_full_flow_over_the_frappe_repo_stores_json_text_and_utc_times(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        raw = self.store.table("Content Variant")
        variant = next(iter(raw.values()))
        self.assertIsInstance(variant["hashtags"], str)                      # JSON text column, as in the database
        self.assertEqual(json.loads(variant["media"])[0]["revision"], 1)
        view = self.svc.schedule_item("acme", "mgr@acme", name, NOW + 3600)
        stored = next(iter(raw.values()))["scheduled_for"]
        self.assertEqual(stored, datetime.fromtimestamp(NOW + 3600, timezone.utc).replace(tzinfo=None))
        self.assertEqual(view["variants"][0]["scheduled_for"], "2027-01-15T09:00:00Z")
        self.assertEqual(view["status"], "Scheduled")
        self.assertEqual(self.svc.get_item("acme", "usr@acme", name)["approval_current"], True)

    def test_filters_search_paging_and_the_calendar_work_on_database_style_rows(self):
        self.svc.create_item("acme", "usr@acme", "Eid sale", planned_at=NOW + 86400, variants=[self.w.fb_post(caption="Big discount")])
        self.svc.create_item("acme", "usr@acme", "Winter", planned_at=NOW + 2 * 86400,
                             variants=[{"channel": "linkedin", "account": "acme-li", "caption": "Warm clothes"}])
        self.svc.create_item("beta", "usr@beta", "Eid sale", planned_at=NOW + 86400, variants=[self.w.fb_post("beta")])
        self.assertEqual(self.svc.list_items("acme", "usr@acme")["total"], 2)
        self.assertEqual([i["title"] for i in self.svc.list_items("acme", "usr@acme", q="discount")["items"]], ["Eid sale"])
        self.assertEqual([i["title"] for i in self.svc.list_items("acme", "usr@acme", channel="linkedin")["items"]], ["Winter"])
        self.assertEqual(self.svc.list_items("acme", "usr@acme", q="nothing-like-this")["total"], 0)
        second = self.svc.list_items("acme", "usr@acme", page=2, page_size=1)
        self.assertEqual((len(second["items"]), second["total"], second["has_more"]), (1, 2, False))
        entries = self.svc.calendar("acme", "usr@acme", NOW, NOW + 5 * 86400)["entries"]
        self.assertEqual(sorted(e["title"] for e in entries), ["Eid sale", "Winter"])
        self.assertEqual(self.svc.list_items("beta", "usr@beta")["total"], 1)

    def test_publication_refs_and_legacy_posts_leave_out_the_ones_made_here(self):
        fp = self.fp
        name = self.w.approved_item(variants=[self.w.fb_post()])
        ref = "SSP-1"
        self.store.table("Sales Social Post")[ref] = {"name": ref, "company": "acme", "title": "ours", "status": "Scheduled",
                                                      "scheduled_at": datetime(2027, 1, 15, 15, 0), "campaign": None, "content": "c"}
        self.store.table("Sales Social Post")["SSP-2"] = {"name": "SSP-2", "company": "acme", "title": "old", "status": "Scheduled",
                                                          "scheduled_at": datetime(2027, 1, 15, 15, 0), "campaign": None, "content": "c"}
        self.store.table("Sales Social Account")["A1"] = {"name": "A1", "account_name": "Page"}
        self.store.table("Sales Social Post Target")["T1"] = {"parent": "SSP-2", "platform": "Facebook Page", "social_account": "A1"}
        variant = self.w.repo_c.variants_of(name)[0]
        self.w.repo_c.update("variant", variant["name"], publication=ref, publication_doctype="Sales Social Post")
        self.assertEqual(self.w.repo_c.publication_refs("acme", "Sales Social Post"), {ref})
        self.assertEqual(self.w.repo_c.publication_refs("beta", "Sales Social Post"), set())
        posts = fp.FrappeLegacyPosts().between("acme", NOW - 30 * 86400, NOW + 30 * 86400)
        self.assertEqual([p["name"] for p in posts], ["SSP-2"])
        self.assertEqual(posts[0]["targets"], [{"platform": "Facebook Page", "account_label": "Page"}])
        self.assertEqual(fp.FrappeLegacyPosts().between("beta", NOW - 30 * 86400, NOW + 30 * 86400), [])

    def test_the_text_post_path_creates_an_approved_post_with_the_exact_text(self):
        fake_agent = ModuleType("reckon_sales_agent.agents.social_agent")
        calls = []
        fake_agent.submit = lambda doc: (calls.append("submit"), doc.db_set("status", "Pending Approval"))
        fake_agent.approve = lambda doc, acknowledge_issues=False: (calls.append("approve"), doc.db_set("status", "Approved"))[1]
        self.store.table("Content Item")["CITEM-1"] = {"name": "CITEM-1", "title": "Eid", "language": "English", "campaign": None}
        self.store.table("Sales Social Account")["acme-fb"] = {"name": "acme-fb", "platform": "Facebook Page"}
        with patch.dict(sys.modules, {"reckon_sales_agent.agents.social_agent": fake_agent}):
            post = self.fp.FrappeTextPosts().schedule("acme", "mgr@acme", "CITEM-1", {
                "account": "acme-fb", "caption": "Hello #Eid", "hashtags": ["#eid", "#sale"], "link": "", "alt_text": ""},
                "Hello #Eid\n\n#sale", None)
        doc = self.store.table("Sales Social Post")[post]
        self.assertEqual((doc["company"], doc["content"], doc["hashtags"]), ("acme", "Hello #Eid", "#eid #sale"))
        self.assertEqual(calls, ["submit", "approve"])
        self.assertEqual(self.store.enqueued[0][1]["post"], post)                      # publish-now is queued
        with self.assertRaises(ValidationFailed):
            self.fp.FrappeTextPosts().cancel("beta", post)                              # another Company's post looks missing
        self.fp.FrappeTextPosts().cancel("acme", post)
        self.assertEqual(self.fp.FrappeTextPosts().state("acme", post)["status"], "cancelled")

    def test_the_text_post_job_never_sends_content_that_changed_after_approval(self):
        fake_agent = ModuleType("reckon_sales_agent.agents.social_agent")
        sent = []
        fake_agent.publish = lambda doc: sent.append(doc.name)
        name = self.w.approved_item(variants=[self.w.fb_post()])
        self.store.table("Sales Social Post")["SSP-9"] = {"doctype": "Sales Social Post", "name": "SSP-9", "company": "acme",
                                                          "status": "Approved", "targets": []}
        variant = self.w.repo_c.variants_of(name)[0]
        self.w.repo_c.update("variant", variant["name"], publication="SSP-9", publication_doctype="Sales Social Post",
                             status="Scheduled")
        self.w.repo_c.update("variant", variant["name"], caption="Edited behind our back")
        with patch.dict(sys.modules, {"reckon_sales_agent.agents.social_agent": fake_agent}):
            self.fp.run_text_post("SSP-9")
        self.assertEqual(sent, [])
        self.assertEqual(self.store.table("Sales Social Post")["SSP-9"]["status"], "Cancelled")

    def test_tasks_are_escaped_and_company_checked(self):
        self.store.table("Content Item")["CITEM-1"] = {"name": "CITEM-1", "company": "acme"}
        tasks = self.fp.FrappeTasks()
        task = tasks.create("acme", "mgr@acme", "CITEM-1", "<b>Title</b>", "X", "Hello <script>alert(1)</script>\nSecond", NOW)
        text = self.store.table("ToDo")[task]["description"]
        self.assertNotIn("<script>", text)
        self.assertIn("<br>", text)
        with self.assertRaises(ValidationFailed):
            tasks.close("beta", task)
        tasks.close("acme", task)
        self.assertEqual(self.store.table("ToDo")[task]["status"], "Closed")

    def test_accounts_are_the_companys_enabled_ones(self):
        t = self.store.table("Sales Social Account")
        t["a"] = {"name": "a", "company": "acme", "enabled": 1, "platform": "Facebook Page", "account_name": "Page"}
        t["b"] = {"name": "b", "company": "beta", "enabled": 1, "platform": "Facebook Page", "account_name": "Other"}
        t["c"] = {"name": "c", "company": "acme", "enabled": 0, "platform": "LinkedIn", "account_name": "Off"}
        accounts = self.fp.FrappeAccounts()
        self.assertEqual([x["account"] for x in accounts.accounts("acme")], ["a"])
        t["d"] = {"name": "d", "company": "acme", "enabled": 1, "platform": "LinkedIn", "account_name": "Dead", "last_error": "refused"}
        t["e"] = {"name": "e", "company": "acme", "enabled": 1, "platform": "LinkedIn", "account_name": "Old",
                  "token_expires_on": "2026-12-01"}
        flags = {x["account"]: x["needs_reconnect"] for x in accounts.accounts("acme")}
        self.assertEqual(flags, {"a": False, "d": True, "e": True})
        del t["d"], t["e"]
        self.assertTrue(accounts.ok("acme", "facebook", "a"))
        self.assertFalse(accounts.ok("acme", "facebook", "b"))
        self.assertFalse(accounts.ok("acme", "linkedin", "c"))
        self.assertFalse(accounts.ok("acme", "linkedin", "a"))

    def test_metrics_reader_returns_nothing_until_the_metric_doctype_exists(self):
        self.assertEqual(self.fp.FrappeMetricsReader().read("acme", 0, NOW), [])
        from reckon_sales_agent.content_studio.ports import get_port

        self.assertEqual(get_port("metrics_reader").read("acme", 0, NOW), [])


if __name__ == "__main__":
    unittest.main()
