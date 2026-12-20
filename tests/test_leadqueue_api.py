"""Review queue v2 API over an in-memory fake Frappe: Company isolation, filters, counts, bulk actions with partial
failures, permission refusals, saved views, score drawer, duplicate panel and the not-in-CRM list."""
import copy
import importlib
import itertools
import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))


class PermissionError_(Exception):
    pass


class DoesNotExist(Exception):
    pass


class Validation(Exception):
    pass


class _AttrDict(dict):
    __getattr__ = dict.get


class Store:
    def __init__(self):
        self.t: dict[str, dict] = {}
        self.ids = itertools.count(100)
        self.roles = ["Reckon Sales Agent Manager"]
        self.denied: set[str] = set()
        self.defaults: dict = {}
        self.calls: list = []
        self.log: list = []
        self.snapshots: dict = {}

    def tab(self, dt):
        return self.t.setdefault(dt, {})


def _match_one(row, cond):
    field, op, val = cond
    cur = row.get(field)
    if op == "=":
        return cur == val
    if op == "!=":
        return cur != val
    if op == "like":
        return str(val).strip("%").lower() in str(cur or "").lower() if cur else False
    if op == ">=":
        return cur is not None and cur >= val
    if op == "<=":
        return cur is not None and cur <= val
    if op == "in":
        return cur in val
    if op == "is":
        return bool(cur) if val == "set" else not cur
    raise AssertionError(f"fake get_list does not know {op}")


def _match(row, filters):
    if isinstance(filters, dict):
        return all(_match_one(row, [k, "=", v]) if not isinstance(v, list) else _match_one(row, [k, *v])
                   for k, v in filters.items())
    return all(_match_one(row, c) for c in (filters or []))


class Doc(types.SimpleNamespace):
    def __getattr__(self, k):
        if k.startswith("_"):
            raise AttributeError(k)
        return None

    def get(self, k, d=None):
        v = getattr(self, k, None)
        return d if v is None else v

    def check_permission(self, ptype="read"):
        if self.name in self._s.denied:
            raise PermissionError_(self.name)

    def append(self, field, row):
        getattr(self, field).append(row)

    def save(self):
        self._s.tab(self.doctype)[self.name] = {k: v for k, v in vars(self).items() if k != "_s"}

    def insert(self, **kw):
        row = {k: v for k, v in vars(self).items() if k != "_s"}
        row["name"] = row.get("name") or f"NEW-{next(self._s.ids)}"
        self._s.tab(row["doctype"])[row["name"]] = row
        self.name = row["name"]
        return self


def make_frappe(s: Store):
    f = types.ModuleType("frappe")
    f.PermissionError, f.DoesNotExistError, f.ValidationError = PermissionError_, DoesNotExist, Validation
    f._ = lambda x: x
    f._dict = _AttrDict
    f.local = types.SimpleNamespace(message_log=[])
    f.session = types.SimpleNamespace(user="mgr@acme")
    f.get_roles = lambda: list(s.roles)
    f.generate_hash = lambda length=10: "h" * length

    def throw(msg, exc=None):
        raise (exc or Validation)(msg)
    f.throw = throw
    f.log_error = lambda **kw: s.log.append(kw)
    f.whitelist = lambda **kw: (lambda fn: fn)

    def order(rows, order_by):
        for part in reversed([p.strip() for p in (order_by or "").split(",") if p.strip()]):
            bits = part.split()
            col, desc = bits[0], len(bits) > 1 and bits[1] == "desc"
            rows.sort(key=lambda r: (r.get(col) is None, r.get(col) if r.get(col) is not None else 0), reverse=desc)
        return rows

    def get_list(dt, filters=None, fields=None, order_by=None, start=0, page_length=20, group_by=None):
        rows = [r for r in s.tab(dt).values() if _match(r, filters)]
        if fields and any("count(" in x for x in fields):
            if group_by:
                groups: dict = {}
                for r in rows:
                    groups[r.get(group_by)] = groups.get(r.get(group_by), 0) + 1
                out = [{group_by: k, "n": n} for k, n in groups.items()]
                return out[start: start + page_length]
            return [{"n": len(rows)}]
        if group_by:
            seen: dict = {}
            for r in rows:
                seen.setdefault(r.get(group_by), r)
            rows = list(seen.values())
        rows = order([dict(r) for r in rows], order_by)[start: start + page_length]
        return [{k: r.get(k) for k in (fields or r)} for r in rows]

    def get_all(dt, filters=None, fields=None, pluck=None, limit=None, order_by=None):
        rows = [r for r in s.tab(dt).values() if _match(r, filters)][: limit or 10**9]
        if pluck:
            return [r.get(pluck) for r in rows]
        return [_AttrDict({k: r.get(k) for k in (fields or r)}) for r in rows]

    def get_doc(a, name=None):
        if isinstance(a, dict):
            return Doc(_s=s, **a)
        if name not in s.tab(a):
            raise KeyError(name)
        return Doc(_s=s, **copy.deepcopy(s.tab(a)[name]))

    def get_value(dt, flt, field="name", as_dict=False):
        rows = [r for r in s.tab(dt).values() if (_match(r, flt) if isinstance(flt, (dict, list)) else r["name"] == flt)]
        if not rows:
            return None
        if isinstance(field, list):
            return _AttrDict({k: rows[0].get(k) for k in field})
        return rows[0].get(field)

    def count(dt, flt=None):
        return len([r for r in s.tab(dt).values() if _match(r, flt)])

    def exists(dt, flt=None):
        if dt == "DocType":
            return True
        if isinstance(flt, (dict, list)):
            return any(_match(r, flt) for r in s.tab(dt).values())
        return flt in s.tab(dt)

    def savepoint(name):
        s.snapshots[name] = copy.deepcopy(s.t)

    def rollback(save_point=None):
        s.t.clear()
        s.t.update(copy.deepcopy(s.snapshots[save_point]))

    f.get_list, f.get_all, f.get_doc = get_list, get_all, get_doc
    f.db = types.SimpleNamespace(count=count, get_value=get_value, savepoint=savepoint, rollback=rollback, exists=exists)
    f.defaults = types.SimpleNamespace(get_user_default=lambda k: s.defaults.get(k),
                                       set_user_default=lambda k, v: s.defaults.__setitem__(k, v))
    utils = types.ModuleType("frappe.utils")
    utils.nowdate = lambda: "2026-12-14"
    f.utils = utils
    rl = types.ModuleType("frappe.rate_limiter")
    rl.rate_limit = lambda **kw: (lambda fn: fn)
    f.rate_limiter = rl
    return f, rl, utils


A, B = "Acme Ltd", "Other Ltd"


class Base(unittest.TestCase):
    def setUp(self):
        self.s = Store()
        s = self.s
        frappe, rl, utils = make_frappe(s)
        usage = types.ModuleType("reckon_sales_agent.usage")
        usage.log_activity = lambda company, action, ref=None, summary="", **kw: s.calls.append(("activity", company, action))
        usage.assert_entitled = lambda company: s.calls.append(("entitled", company))
        tenant = types.ModuleType("reckon_sales_agent.tenant")
        tenant.current_company = lambda: A
        tenant.get_tenant_doc = self._tenant
        sync = types.ModuleType("reckon_sales_agent.crm_sync")
        sync.review = self._review
        sync.sync_to_crm = self._sync
        sync._syncable = lambda p: {k: p.get(k) for k in ("business_name", "email", "phone")
                                    if p.get(k) and not (p.get("provenance_json") == "restricted" and k == "business_name")}
        tagsvc = types.ModuleType("reckon_sales_agent.campaigns.tag_service")
        tagsvc.add_tags = self._add_tags
        own = types.ModuleType("reckon_sales_agent.agents.ownership")
        own.reassign = lambda company, name, user: (s.tab("Sales Prospect")[name].__setitem__("sales_owner", user) or 2)
        engine = types.ModuleType("reckon_sales_agent.campaigns.engine")
        engine.eligibility = lambda p, c=None: (bool(p.email), "Reachable by Email" if p.email else "Email: no address")
        jobs = types.ModuleType("reckon_sales_agent.jobs")
        jobs.enqueue_research = lambda company, names: s.calls.append(("research", company, list(names)))
        mods = {"frappe": frappe, "frappe.rate_limiter": rl, "frappe.utils": utils, "reckon_sales_agent.usage": usage,
                "reckon_sales_agent.tenant": tenant, "reckon_sales_agent.crm_sync": sync,
                "reckon_sales_agent.campaigns.tag_service": tagsvc, "reckon_sales_agent.agents.ownership": own,
                "reckon_sales_agent.campaigns.engine": engine, "reckon_sales_agent.jobs": jobs}
        p = patch.dict(sys.modules, mods)
        p.start()
        self.addCleanup(p.stop)
        sys.modules.pop("reckon_sales_agent.api_v1_leadqueue", None)
        self.addCleanup(sys.modules.pop, "reckon_sales_agent.api_v1_leadqueue", None)
        self.api = importlib.import_module("reckon_sales_agent.api_v1_leadqueue")
        self.frappe = frappe
        self.seed()

    # fakes of the services the API calls -------------------------------------------------
    def _tenant(self, dt, name, ptype="read"):
        doc = self.frappe.get_doc(dt, name)
        doc.check_permission(ptype)
        return doc

    def _review(self, doc, action, notes=None):
        if doc.name == "P-boom":
            raise RuntimeError("secret database detail")
        if doc.name == "P-invalid":
            raise Validation("Business name is missing.")
        status = {"approve": "Approved", "reject": "Rejected", "defer": "Deferred"}[action]
        self.s.tab("Sales Prospect")[doc.name]["review_status"] = status
        doc.review_status = status
        self.frappe.local.message_log.append({"message": "popup"})
        if action == "approve" and doc.provenance_json != "restricted":
            self.s.tab("Sales Prospect")[doc.name]["crm_lead"] = "LEAD-" + doc.name

    def _sync(self, doc):
        self.s.tab("Sales Prospect")[doc.name]["crm_lead"] = "LEAD-" + doc.name

    def _add_tags(self, company, name, tags, source=""):
        row = self.s.tab("Sales Prospect")[name]
        have = [t for t in (row.get("tags") or "").split(",") if t]
        added = [t for t in tags if t not in have]
        row["tags"] = ",".join(have + added)
        return added

    def prospect(self, name, company=A, **kw):
        row = {"doctype": "Sales Prospect", "name": name, "company": company, "business_name": name.title(),
               "review_status": "Pending", "fit_score": 50, "deal_probability": 30,
               "creation": f"2026-12-{10 + len(self.s.tab('Sales Prospect')) % 18:02d}"}
        row.update(kw)
        self.s.tab("Sales Prospect")[name] = row
        return row

    def seed(self):
        self.prospect("P-1", city="Dhaka", industry="Garments", source_type="places", email="info@a.com",
                      phone="01711111111", fit_score=80, website="https://a.com", qualification_status="Qualified",
                      identity_confidence=90)
        self.prospect("P-2", city="Dhaka", industry="Food", source_type="extension", email="x@gmail.com", fit_score=40,
                      possible_duplicate_of="P-1", qualification_status="Needs Review", identity_confidence=50)
        self.prospect("P-3", city="Chattogram", industry="Garments", source_type="import", phone="123", fit_score=65)
        self.prospect("P-4", city="Dhaka", source_type="places", review_status="Approved", fit_score=90, crm_lead="LEAD-4")
        self.prospect("P-5", review_status="Approved", provenance_json="restricted", source_type="places", email="z@z.com")
        self.prospect("P-6", review_status="Approved", email="y@y.com", phone="01822222222")
        self.prospect("P-7", review_status="Pending", merged_into="P-1")
        self.prospect("P-boom")
        self.prospect("P-invalid")
        self.prospect("X-1", company=B, city="Dhaka", fit_score=99, source_type="places", email="o@o.com")
        self.prospect("X-2", company=B, review_status="Approved")
        for dt, name, row in (
            ("Sales Campaign", "C-1", {"company": A, "campaign_name": "Garments push", "status": "Draft"}),
            ("Sales Campaign", "C-live", {"company": A, "campaign_name": "Live", "status": "Active"}),
            ("Sales Campaign", "C-pilot", {"company": A, "campaign_name": "Pilot", "status": "Draft", "pilot_mode": 1}),
            ("Sales Campaign", "C-B", {"company": B, "campaign_name": "Theirs", "status": "Draft"}),
            ("Sales Campaign Member", "M-1", {"company": A, "campaign": "C-1", "prospect": "P-1"}),
            ("Sales Campaign Member", "M-2", {"company": A, "campaign": "C-live", "prospect": "P-3"}),
            ("Sales Audience", "L-1", {"company": A, "audience_name": "VIPs", "audience_type": "Specific people", "members": []}),
            ("Sales Audience", "L-seg", {"company": A, "audience_name": "Seg", "audience_type": "Segment", "members": []}),
            ("Sales Audience", "L-B", {"company": B, "audience_name": "Theirs", "audience_type": "Specific people", "members": []}),
            ("Tenant User Assignment", "T-1", {"user": "ann@acme", "company": A, "active": 1}),
            ("Tenant User Assignment", "T-2", {"user": "bob@other", "company": B, "active": 1}),
            ("User", "ann@acme", {"enabled": 1, "full_name": "Ann"}),
            ("User", "bob@other", {"enabled": 1, "full_name": "Bob"}),
        ):
            self.s.tab(dt)[name] = {"doctype": dt, "name": name, **row}

    def names(self, data):
        return [r["name"] for r in data["rows"]]


class ListTests(Base):
    def test_default_lists_only_my_company_pending_not_merged(self):
        d = self.api.get_queue()
        self.assertEqual(set(self.names(d)), {"P-1", "P-2", "P-3", "P-boom", "P-invalid"})
        self.assertEqual(d["total"], 5)

    def test_other_company_never_listed_even_for_all_statuses(self):
        d = self.api.get_queue({"review_status": ""})
        self.assertFalse([n for n in self.names(d) if n.startswith("X-")])
        self.assertEqual(d["counts"]["Approved"], 3)   # P-4, P-5, P-6 (X-2 belongs to another Company)

    def test_a_forged_company_filter_is_ignored(self):
        d = self.api.get_queue({"company": B, "review_status": ""})
        self.assertFalse([n for n in self.names(d) if n.startswith("X-")])

    def test_filters(self):
        def q(**f):
            return set(self.names(self.api.get_queue({"review_status": "", **f})))
        self.assertEqual(q(source_type="extension"), {"P-2"})
        self.assertEqual(q(source_type="import"), {"P-3"})
        self.assertEqual(q(city="dhaka") - {"P-4"}, {"P-1", "P-2"})
        self.assertEqual(q(industry="Garments"), {"P-1", "P-3"})
        self.assertEqual(q(score_min=60, score_max=85), {"P-1", "P-3"})
        self.assertEqual(q(has_phone="yes", has_email="yes"), {"P-1", "P-6"})
        self.assertEqual(q(duplicate="yes"), {"P-2"})
        self.assertEqual(q(qualification="Needs Review"), {"P-2"})
        self.assertEqual(q(identity_min=60), {"P-1"})
        self.assertEqual(q(campaign="C-1"), {"P-1"})
        self.assertEqual(q(q="P-4"), {"P-4"})

    def test_campaign_of_another_company_matches_nothing(self):
        self.s.tab("Sales Campaign Member")["M-X"] = {"doctype": "Sales Campaign Member", "name": "M-X", "company": B,
                                                      "campaign": "C-B", "prospect": "X-1"}
        self.assertEqual(self.api.get_queue({"review_status": "", "campaign": "C-B"})["total"], 0)

    def test_email_and_phone_check_filters(self):
        d = self.api.get_queue({"review_status": "", "email_status": "Free mailbox"})
        self.assertEqual(self.names(d), ["P-2"])
        self.assertEqual(d["rows"][0]["email_status"], "Free mailbox")
        d = self.api.get_queue({"review_status": "", "phone_status": "Mobile"})
        self.assertEqual(set(self.names(d)), {"P-1", "P-6"})
        d = self.api.get_queue({"review_status": "", "phone_status": "Check number"})
        self.assertEqual(self.names(d), ["P-3"])
        self.assertEqual(self.api.get_queue({"phone_status": "Mobile"})["counts"], {})

    def test_sort_choices_and_unknown_sort(self):
        d = self.api.get_queue({"review_status": ""}, "fit")
        self.assertEqual(d["rows"][0]["name"], "P-4")
        d = self.api.get_queue({"review_status": ""}, "name")
        titles = [self.s.tab("Sales Prospect")[n]["business_name"] for n in self.names(d)]
        self.assertEqual(titles, sorted(titles))
        d = self.api.get_queue({"review_status": ""}, "bogus; drop table")
        self.assertEqual(d["rows"], self.api.get_queue({"review_status": ""}, "best")["rows"])  # falls back to the default

    def test_paging_total_and_page_size(self):
        for i in range(120):
            self.prospect(f"B-{i:03d}", fit_score=i % 100)
        d = self.api.get_queue({"review_status": "Pending"})
        self.assertEqual((d["total"], len(d["rows"]), d["page"], d["page_size"]), (125, 50, 1, 50))
        d3 = self.api.get_queue({"review_status": "Pending"}, "best", 3)
        self.assertEqual((len(d3["rows"]), d3["page"]), (25, 3))
        late = self.api.get_queue({"review_status": "Pending"}, "best", 99)
        self.assertEqual(late["page"], 3)
        seen = set()
        for page in (1, 2, 3):
            seen |= set(self.names(self.api.get_queue({"review_status": "Pending"}, "best", page)))
        self.assertEqual(len(seen), 125)

    def test_wide_path_pages(self):
        for i in range(60):
            self.prospect(f"G-{i:03d}", email=f"a{i}@gmail.com")
        d = self.api.get_queue({"review_status": "Pending", "email_status": "Free mailbox"}, "best", 2)
        self.assertEqual((d["total"], len(d["rows"]), d["page"]), (61, 11, 2))

    def test_role_needed(self):
        self.s.roles = ["Guest"]
        with self.assertRaises(PermissionError_):
            self.api.get_queue()
        with self.assertRaises(PermissionError_):
            self.api.get_filter_options()

    def test_filter_options_are_this_companys(self):
        o = self.api.get_filter_options()
        self.assertEqual(set(o["source_types"]), {"places", "extension", "import"})
        self.assertEqual({c["name"] for c in o["campaigns"]}, {"C-1", "C-live", "C-pilot"})
        self.assertEqual([x["name"] for x in o["lists"]], ["L-1"])
        self.assertEqual([u["user"] for u in o["owners"]], ["ann@acme"])
        self.assertTrue(o["can_approve"])


class BulkTests(Base):
    def run_bulk(self, action, names, options=None):
        return self.api.bulk_action(action, names, options)

    def status(self, name):
        return self.s.tab("Sales Prospect")[name]["review_status"]

    def test_approve_partial_failure_keeps_the_rest(self):
        d = self.run_bulk("approve", ["P-1", "P-boom", "P-invalid", "P-5", "X-1", "NOPE"])
        by = {r["name"]: r for r in d["results"]}
        self.assertTrue(by["P-1"]["ok"])
        self.assertIn("added to the CRM", by["P-1"]["message"])
        self.assertTrue(by["P-5"]["ok"])
        self.assertIn("not in the CRM yet", by["P-5"]["message"])
        self.assertEqual(by["P-invalid"]["message"], "Business name is missing.")
        self.assertEqual(by["P-boom"]["message"], "Something went wrong with this record. Nothing was changed for it.")
        self.assertNotIn("secret", json.dumps(d))
        self.assertEqual(by["X-1"], {"name": "X-1", "ok": False, "message": "Not found."})
        self.assertFalse(by["NOPE"]["ok"])
        self.assertEqual((d["done"], d["failed"]), (2, 4))
        self.assertEqual((self.status("P-1"), self.status("X-1")), ("Approved", "Pending"))
        self.assertEqual(self.frappe.local.message_log, [])   # services' popups do not pile up
        self.assertTrue(self.s.log)                             # the unexpected error went to the error log

    def test_a_failed_row_is_rolled_back(self):
        original = self._review

        def half_then_fail(doc, action, notes=None):
            self.s.tab("Sales Prospect")[doc.name]["review_status"] = "Approved"
            raise RuntimeError("late failure")
        self.api.__dict__["HANDLERS"]["approve"] = lambda c, d, o: half_then_fail(d, "approve")
        d = self.run_bulk("approve", ["P-1"])
        self.assertFalse(d["results"][0]["ok"])
        self.assertEqual(self.status("P-1"), "Pending")
        self.assertTrue(original)

    def test_another_company_row_is_never_changed_by_any_action(self):
        for action, opts in (("approve", {}), ("reject", {}), ("defer", {}), ("research", {}), ("tag", {"tags": "x"}),
                             ("assign", {"user": "ann@acme"}), ("campaign", {"campaign": "C-1"}),
                             ("list", {"list": "L-1"}), ("sync", {})):
            before = copy.deepcopy(self.s.tab("Sales Prospect")["X-2"])
            d = self.run_bulk(action, ["X-2"], opts)
            self.assertFalse(d["results"][0]["ok"], action)
            self.assertEqual(d["results"][0]["message"], "Not found.", action)
            self.assertEqual(self.s.tab("Sales Prospect")["X-2"], before, action)
        self.assertFalse([c for c in self.s.calls if c[0] == "research"])

    def test_cross_company_campaign_list_and_owner_refused(self):
        for action, opts in (("campaign", {"campaign": "C-B"}), ("list", {"list": "L-B"}), ("assign", {"user": "bob@other"})):
            with self.assertRaises((Validation, DoesNotExist)):
                self.run_bulk(action, ["P-1"], opts)
        self.assertIsNone(self.s.tab("Sales Prospect")["P-1"].get("sales_owner"))
        self.assertFalse(self.s.tab("Sales Audience")["L-B"]["members"])

    def test_permission_refusals(self):
        self.s.roles = ["Reckon Sales Agent User"]            # can view and defer, cannot approve
        for action in ("approve", "reject", "assign", "campaign", "list", "sync"):
            with self.assertRaises(PermissionError_):
                self.run_bulk(action, ["P-1"], {})
        self.assertEqual(self.status("P-1"), "Pending")
        d = self.run_bulk("defer", ["P-1"])
        self.assertTrue(d["results"][0]["ok"])
        self.s.denied.add("P-2")                               # no write permission on this one record
        d = self.run_bulk("defer", ["P-2", "P-3"])
        self.assertEqual([r["ok"] for r in d["results"]], [False, True])
        self.assertEqual(d["results"][0]["message"], "You are not allowed to change this record.")
        self.s.roles = ["Guest"]
        with self.assertRaises(PermissionError_):
            self.run_bulk("defer", ["P-1"])

    def test_input_checks(self):
        for bad in ([], None, [f"P-{i}" for i in range(201)]):
            with self.assertRaises(Validation):
                self.run_bulk("defer", bad)
        with self.assertRaises(Validation):
            self.run_bulk("delete_everything", ["P-1"])
        d = self.run_bulk("defer", json.dumps(["P-1", "P-1"]))          # the browser may send JSON text; repeats collapse
        self.assertEqual(len(d["results"]), 1)

    def test_merged_record_is_refused(self):
        d = self.run_bulk("approve", ["P-7"])
        self.assertEqual(d["results"][0]["message"], "This record was merged into another lead.")

    def test_tag(self):
        d = self.run_bulk("tag", ["P-1", "P-2"], {"tags": "Hot, hot, vip"})
        self.assertEqual(d["done"], 2)
        self.assertEqual(self.s.tab("Sales Prospect")["P-1"]["tags"], "hot,vip")
        self.assertEqual(self.run_bulk("tag", ["P-1"], {"tags": "hot"})["results"][0]["message"], "Already had the tag.")
        with self.assertRaises(Validation):
            self.run_bulk("tag", ["P-1"], {"tags": " , "})

    def test_assign_owner_must_be_on_the_team(self):
        d = self.run_bulk("assign", ["P-1"], {"user": "ann@acme"})
        self.assertIn("Owner set", d["results"][0]["message"])
        self.assertEqual(self.s.tab("Sales Prospect")["P-1"]["sales_owner"], "ann@acme")
        with self.assertRaises(Validation):
            self.run_bulk("assign", ["P-1"], {"user": "bob@other"})

    def test_campaign(self):
        d = self.run_bulk("campaign", ["P-1", "P-3"], {"campaign": "C-1"})
        by = {r["name"]: r for r in d["results"]}
        self.assertEqual(by["P-1"]["message"], "Added to the campaign.")
        self.assertTrue(by["P-3"]["message"].startswith("Added, but it cannot be contacted"))
        members = [m for m in self.s.tab("Sales Campaign Member").values() if m.get("idempotency_key")]
        self.assertEqual({(m["prospect"], m["status"]) for m in members}, {("P-1", "Active"), ("P-3", "Ineligible")})
        again = self.run_bulk("campaign", ["P-1"], {"campaign": "C-1"})
        self.assertEqual(again["results"][0]["message"], "Already in this campaign.")
        self.assertEqual(len([m for m in self.s.tab("Sales Campaign Member").values() if m.get("idempotency_key")]), 2)
        for bad in ("C-live", "C-pilot"):
            with self.assertRaises(Validation):
                self.run_bulk("campaign", ["P-1"], {"campaign": bad})

    def test_list(self):
        d = self.run_bulk("list", ["P-1", "P-2"], {"list": "L-1"})
        self.assertEqual(d["done"], 2)
        self.assertEqual([m["reference_name"] for m in self.s.tab("Sales Audience")["L-1"]["members"]], ["P-1", "P-2"])
        self.assertEqual(self.run_bulk("list", ["P-1"], {"list": "L-1"})["results"][0]["message"], "Already on the list.")
        with self.assertRaises(Validation):
            self.run_bulk("list", ["P-1"], {"list": "L-seg"})

    def test_research_queues_only_my_rows_once(self):
        d = self.run_bulk("research", ["P-1", "X-1", "P-2"])
        self.assertEqual([r["ok"] for r in d["results"]], [True, False, True])
        self.assertIn(("research", A, ["P-1", "P-2"]), self.s.calls)
        self.assertIn(("entitled", A), self.s.calls)

    def test_sync_needs_an_approved_prospect(self):
        d = self.run_bulk("sync", ["P-1", "P-6"])
        self.assertEqual([r["ok"] for r in d["results"]], [False, True])
        self.assertEqual(self.s.tab("Sales Prospect")["P-6"]["crm_lead"], "LEAD-P-6")

    def test_activity_is_logged(self):
        self.run_bulk("defer", ["P-1"])
        self.assertIn(("activity", A, "queue_bulk_defer"), self.s.calls)


class PanelTests(Base):
    def test_not_in_crm_lists_reasons_for_my_company_only(self):
        d = self.api.get_not_in_crm()
        self.assertEqual({r["name"] for r in d["rows"]}, {"P-5", "P-6"})
        by = {r["name"]: r for r in d["rows"]}
        self.assertEqual(by["P-5"]["reason"]["code"], "name_restricted")
        self.assertEqual(by["P-6"]["reason"]["code"], "not_synced")
        self.assertNotIn("provenance_json", by["P-5"])
        self.assertEqual(d["total"], 2)

    def test_skipped_log_says_it_needs_a_doctype(self):
        d = self.api.get_skipped_log()
        self.assertFalse(d["available"])
        self.assertEqual(d["rows"], [])

    def test_explain(self):
        self.s.tab("Sales Prospect")["P-1"]["latest_qualification"] = "Q-1"
        self.s.tab("Sales Prospect")["P-1"]["latest_research"] = "R-1"
        self.s.tab("Sales Qualification")["Q-1"] = {
            "doctype": "Sales Qualification", "name": "Q-1", "company": A, "result": "Qualified", "fit_score": 71,
            "explanation": "Industry matches: garments.", "unknowns": "No website evidence collected."}
        d = self.api.get_score_explanation("P-1")
        self.assertEqual(d["why"], ["Industry matches: garments."])
        self.assertEqual(d["unknowns"], ["No website evidence collected."])
        self.assertEqual(d["evidence_report"], "R-1")
        with self.assertRaises(DoesNotExist):
            self.api.get_score_explanation("X-1")
        self.s.denied.add("P-2")
        with self.assertRaises(PermissionError_):
            self.api.get_score_explanation("P-2")

    def test_explain_ignores_another_companys_qualification(self):
        self.s.tab("Sales Prospect")["P-1"]["latest_qualification"] = "Q-X"
        self.s.tab("Sales Qualification")["Q-X"] = {"doctype": "Sales Qualification", "name": "Q-X", "company": B,
                                                    "explanation": "SECRET OF B"}
        self.assertNotIn("SECRET", json.dumps(self.api.get_score_explanation("P-1")))

    def test_duplicate_pair(self):
        d = self.api.get_duplicate_pair("P-2")
        self.assertEqual((d["a"]["name"], d["b"]["name"], d["can_merge"]), ("P-2", "P-1", True))
        with self.assertRaises(Validation):
            self.api.get_duplicate_pair("P-1")
        with self.assertRaises(DoesNotExist):
            self.api.get_duplicate_pair("P-2", "X-1")           # another Company's record looks missing
        self.s.tab("Sales Prospect")["P-1"]["merged_into"] = "P-9"
        self.assertFalse(self.api.get_duplicate_pair("P-2")["can_merge"])


class ViewTests(Base):
    def test_save_list_delete(self):
        views = self.api.save_view("  Garments  in Dhaka ", {"city": "Dhaka", "company": B, "has_email": "yes"}, "fit")
        self.assertEqual(views, [{"name": "Garments in Dhaka", "sort": "fit",
                                  "filters": {"review_status": "Pending", "city": "Dhaka", "has_email": "yes"}}])
        self.assertEqual(self.api.list_views(), views)
        self.assertEqual(self.api.delete_view("Garments in Dhaka"), [])

    def test_views_are_per_user_and_limited(self):
        self.api.save_view("Mine", {}, "best")
        self.s.defaults.clear()                                   # another user's stored defaults are separate
        self.assertEqual(self.api.list_views(), [])
        for i in range(20):
            self.api.save_view(f"v{i}", {}, "best")
        with self.assertRaises(Validation):
            self.api.save_view("one too many", {}, "best")
        self.api.save_view("v3", {"city": "x"}, "name")           # replacing an existing one is fine
        with self.assertRaises(Validation):
            self.api.save_view("  ", {}, "best")

    def test_bad_stored_data_is_ignored(self):
        self.s.defaults["rsa_review_views"] = "not json"
        self.assertEqual(self.api.list_views(), [])
        self.s.defaults["rsa_review_views"] = json.dumps({"x": {"filters": {"city": "A", "bad": 1}, "sort": "zzz"}})
        self.assertEqual(self.api.list_views()[0]["sort"], "best")


class PageFilesTests(unittest.TestCase):
    def test_page_script_calls_only_known_methods(self):
        js = (ROOT / "reckon_sales_agent" / "reckon_sales_agent" / "page" / "sales_review" / "sales_review.js").read_text(encoding="utf8")
        queue = (ROOT / "reckon_sales_agent" / "api_v1_leadqueue.py").read_text(encoding="utf8")
        merge = (ROOT / "reckon_sales_agent" / "api_v1_leadmerge.py").read_text(encoding="utf8")
        for method in re.findall(r'this\.call\("(\w+)"', js):
            self.assertIn(f"def {method}(", queue)
        for method in re.findall(r'RSA_MERGE_API \+ "(\w+)"', js):
            self.assertIn(f"def {method}(", merge)
        self.assertNotIn("frappe.require", js)

    def test_every_page_string_has_a_bangla_row(self):
        import csv
        base = ROOT / "reckon_sales_agent"
        have = set()
        for name in ("bn.csv", "leadconsent_bn.csv", "lead_r2_bn.csv", "lead_r3_bn.csv", "sa_r2_bn.csv", "sa_r3_bn.csv", "b5_bn.csv"):
            with open(base / "translations" / name, encoding="utf8") as fh:
                have |= {r[0] for r in csv.reader(fh) if r}
        js = (base / "reckon_sales_agent" / "page" / "sales_review" / "sales_review.js").read_text(encoding="utf8")
        missing = [m for m in re.findall(r'__\(\s*"((?:[^"\\]|\\.)*)"', js) if m.replace('\\"', '"') not in have]
        self.assertEqual(missing, [])
        py = (base / "api_v1_leadqueue.py").read_text(encoding="utf8")
        missing = [m for m in re.findall(r'\b_\(\s*"((?:[^"\\]|\\.)*)"', py)
                   if not m.endswith(" ") and m.replace('\\"', '"') not in have]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
