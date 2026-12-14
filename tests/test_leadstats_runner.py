"""Discovery usage is reserved before the provider call and the unused part released (LA3, analysis risk 4).

Frappe is replaced by a small double; this proves the order of operations and the arithmetic, not MariaDB behaviour.
"""
import importlib
import sys
import types
import unittest
from unittest import mock


class FakeDb:
    def __init__(self):
        self.ledger = {}  # name -> quantity
        self.rows = {}
        self.commits = 0

    def commit(self):
        self.commits += 1

    def rollback(self, **_):
        pass

    def savepoint(self, *_):
        pass

    def get_value(self, doctype, name, field=None):
        return 0

    def set_value(self, doctype, name, field, value, update_modified=True):
        assert doctype == "Sales Usage Ledger"
        self.ledger[name] = value

    def delete(self, doctype, filters):
        assert doctype == "Sales Usage Ledger"
        self.ledger.pop(filters["name"], None)

    def count(self, *_a, **_k):
        return 0


def make_frappe(db):
    fr = types.ModuleType("frappe")
    fr.db = db
    fr._ = lambda s: s
    fr.ValidationError = type("ValidationError", (Exception,), {})
    fr.PermissionError = type("PermissionError", (Exception,), {})
    fr.whitelist = lambda *a, **k: (lambda f: f)
    fr.log_error = lambda **_k: None
    utils = types.ModuleType("frappe.utils")
    utils.getdate = lambda v=None: v
    utils.now_datetime = lambda: "now"
    utils.nowdate = lambda: "2026-12-14"
    utils.add_days = lambda d, n: d
    fr.utils = utils
    return fr, utils


class Row:
    def __init__(self, keyword, max_results):
        self.keyword, self.location, self.query_text, self.max_results = keyword, "", keyword, max_results
        self.status, self.results, self.name = "Planned", 0, f"row-{keyword}"

    def db_set(self, key, value=None):
        for k, v in (key if isinstance(key, dict) else {key: value}).items():
            setattr(self, k, v)


class Doc(dict):
    __getattr__ = dict.get

    def db_set(self, key, value=None):
        self.update(key if isinstance(key, dict) else {key: value})

    def get(self, key, default=None):
        return dict.get(self, key, default)


class Case(unittest.TestCase):
    def setUp(self):
        self.db = FakeDb()
        fr, utils = make_frappe(self.db)
        saved = {k: sys.modules.get(k) for k in ("frappe", "frappe.utils")}
        sys.modules["frappe"], sys.modules["frappe.utils"] = fr, utils
        self.addCleanup(lambda: [sys.modules.__setitem__(k, v) if v else sys.modules.pop(k, None) for k, v in saved.items()])
        for name in ("reckon_sales_agent.usage", "reckon_sales_agent.discovery.runner"):
            sys.modules.pop(name, None)
        self.addCleanup(lambda: [sys.modules.pop(n, None) for n in ("reckon_sales_agent.usage", "reckon_sales_agent.discovery.runner")])
        # the modules the runner pulls in need more of Frappe than the double offers: stub them whole
        for name in ("reckon_sales_agent.connectors.registry", "reckon_sales_agent.discovery.dedup",
                     "reckon_sales_agent.discovery.normalize", "reckon_sales_agent.discovery.planner",
                     "reckon_sales_agent.research.identity", "reckon_sales_agent.discovery.targeting",
                     "reckon_sales_agent.jobs"):
            stub = mock.MagicMock()
            stub.excluded = lambda *a, **k: False
            stub.foreign_business = lambda *a, **k: False
            stub.market_country = lambda *a, **k: "BD"
            patcher = mock.patch.dict(sys.modules, {name: stub})
            patcher.start()
            self.addCleanup(patcher.stop)
        self.usage = importlib.import_module("reckon_sales_agent.usage")
        self.runner = importlib.import_module("reckon_sales_agent.discovery.runner")
        # usage: a limit of 10 and what is already in the ledger
        self.used = 0
        self.usage.get_limit = lambda company, usage_type: 10
        self.usage.get_used = lambda company, usage_type, period=None: self.used + sum(self.db.ledger.values())
        self.usage.current_period = lambda: "2026-12"
        inserted = []

        class Ledger:
            def __init__(inner, data):
                inner.data = data

            def insert(inner, ignore_permissions=False):
                name = f"L{len(inserted) + 1}"
                inserted.append(name)
                self.db.ledger[name] = inner.data["quantity"]
                return types.SimpleNamespace(name=name)

        fr.get_doc = lambda data: Ledger(data)

    def test_grantable_is_never_more_than_asked_or_available(self):
        self.assertEqual(self.usage.grantable(20, 7), 7)
        self.assertEqual(self.usage.grantable(5, 7), 5)
        self.assertEqual(self.usage.grantable(5, -3), 0)

    def test_reserve_up_to_takes_what_is_left_and_nothing_when_at_the_limit(self):
        self.used = 6
        name, granted = self.usage.reserve_up_to("Acme", "Discovery Result", 20)
        self.assertEqual(granted, 4)
        self.assertEqual(self.db.ledger[name], 4)
        self.assertEqual(self.usage.reserve_up_to("Acme", "Discovery Result", 20), (None, 0))

    def test_release_keeps_only_what_was_used(self):
        name, granted = self.usage.reserve_up_to("Acme", "Discovery Result", 8)
        self.assertEqual(self.usage.release(name, granted, 3), 5)
        self.assertEqual(self.db.ledger[name], 3)
        name2, granted2 = self.usage.reserve_up_to("Acme", "Discovery Result", 2)
        self.assertEqual(self.usage.release(name2, granted2, 0), 2)
        self.assertNotIn(name2, self.db.ledger)  # nothing used: the row goes
        self.assertEqual(self.usage.release(None, 5, 0), 0)

    def run_job(self, rows, discover, used_before=0):
        """Run the runner's loop over ``rows`` with a connector whose search is ``discover``."""
        self.used = used_before
        r = self.runner
        campaign = Doc(planned_queries=rows, targeting_profile=None, source_connector="C", name="D1", auto_research=0,
                       schedule=None, duplicates_found=0)
        campaign.plan_cursor_next = None
        job = Doc(name="J1", company="Acme", progress_done=0, created_count=0, duplicate_count=0, retry_count=0)
        connector = types.SimpleNamespace(discover=discover)
        ledger_doc = r.frappe.get_doc
        r.frappe.get_doc = lambda dt, name=None: (ledger_doc(dt) if isinstance(dt, dict)
                                                  else Doc(connector_type="google_places_api"))
        r.build_connector = lambda doc: connector
        r.field_policy = lambda doc, c: {}
        r.upsert_prospect = lambda *a, **k: ("created", "P")
        r.breaker = types.SimpleNamespace(allow=lambda p: True, record=lambda *a, **k: None)
        finished = []
        r._finish = lambda j, c, status, code=None, detail=None: finished.append((status, code))
        r._log_failed_query = lambda *a, **k: None
        r.frappe.db.get_value = lambda *a, **k: 0
        r.frappe.db.count = lambda *a, **k: 0
        r._run(job, campaign)
        return finished

    def records(self, n):
        return [types.SimpleNamespace(fields={"business_name": f"B{i}"}, retrieved_at=None) for i in range(n)]

    def test_a_company_at_its_limit_never_reaches_the_provider(self):
        calls = []
        finished = self.run_job([Row("a", 5)], lambda q: calls.append(q) or [], used_before=10)
        self.assertEqual(calls, [])
        self.assertEqual(finished, [("Failed", "quota_exceeded")])

    def test_the_provider_is_asked_for_no_more_than_what_is_left(self):
        asked = []
        self.run_job([Row("a", 20)], lambda q: asked.append(q.max_results) or self.records(2), used_before=7)
        self.assertEqual(asked, [3])

    def test_unused_quota_goes_back_after_a_short_answer(self):
        self.run_job([Row("a", 8)], lambda q: self.records(3))
        self.assertEqual(sorted(self.db.ledger.values()), [3])

    def test_a_failed_search_costs_no_quota(self):
        from reckon_sales_agent.connectors.base import ConnectorError

        def boom(query):
            raise ConnectorError("down", permanent=True, code="source_error")

        finished = self.run_job([Row("a", 8)], boom)
        self.assertEqual(self.db.ledger, {})
        self.assertEqual(finished, [("Failed", "source_error")])

    def test_a_crash_inside_the_provider_call_gives_the_quota_back(self):
        def crash(query):
            raise RuntimeError("bug")

        with self.assertRaises(RuntimeError):
            self.run_job([Row("a", 8)], crash)
        self.assertEqual(self.db.ledger, {})

    def test_the_reservation_is_committed_before_the_provider_is_called(self):
        seen = {}

        def discover(query):
            seen["commits"] = self.db.commits
            seen["reserved"] = sum(self.db.ledger.values())
            return []

        self.run_job([Row("a", 4)], discover)
        self.assertGreaterEqual(seen["commits"], 1)
        self.assertEqual(seen["reserved"], 4)


if __name__ == "__main__":
    unittest.main()
