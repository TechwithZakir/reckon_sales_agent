"""api_v1_ops: who may see what, and that the Company is resolved on the server (no bench: Frappe is stubbed)."""
import inspect
import json
import sys
import unittest
from contextlib import contextmanager
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from media_fakes import ADMIN, MANAGER, NOBODY, USER, FrappeThrow, frappe_stub

from reckon_sales_agent.observability.metrics import OpsSnapshot, Section


@contextmanager
def ops(roles, company="Acme", user="u@example.com"):
    state = {"roles": set(roles)}
    stubs = frappe_stub(state)
    stubs["frappe"].conf = SimpleNamespace(get=lambda key, default=None: default)
    tenant = ModuleType("reckon_sales_agent.tenant")
    tenant.current_company = lambda: company
    stubs["reckon_sales_agent.tenant"] = tenant
    asked = []

    def fake_collect(requested_company=None, now=None, registry=None):
        asked.append(requested_company)
        snap = OpsSnapshot(1000.0, requested_company)
        snap.sections["queue"] = Section("queue", True, "platform", {"depth": 500, "oldest_age_seconds": 5000, "failed_jobs": 0})
        snap.sections["drive"] = Section("drive", True, "company", {"revoked_connections": 1, "upload_failures": 0})
        return snap

    with patch.dict(sys.modules, stubs):
        sys.modules.pop("reckon_sales_agent.api_v1_ops", None)
        import reckon_sales_agent.api_v1_ops as mod

        stubs["frappe"].session.user = user
        with patch("reckon_sales_agent.observability.metrics.collect", fake_collect):
            yield mod, asked
    sys.modules.pop("reckon_sales_agent.api_v1_ops", None)


class OpsApiTests(unittest.TestCase):
    def test_it_takes_no_arguments_so_no_company_can_be_sent(self):
        with ops({"System Manager"}) as (mod, _):
            self.assertEqual(list(inspect.signature(mod.get_dashboard).parameters), [])

    def test_a_system_manager_sees_the_whole_site(self):
        with ops({"System Manager"}) as (mod, asked):
            out = mod.get_dashboard()
        self.assertEqual((out["scope"], asked), ("platform", [None]))
        self.assertIn("queue_age", {a["code"] for a in out["alerts"]})

    def test_a_manager_sees_only_their_own_company_resolved_on_the_server(self):
        for roles in (ADMIN, MANAGER):
            with ops(roles, company="Acme") as (mod, asked):
                out = mod.get_dashboard()
            self.assertEqual((out["scope"], out["company"], asked), ("company", "Acme", ["Acme"]))

    def test_an_ordinary_user_and_a_stranger_are_refused_and_nothing_is_collected(self):
        for roles in (USER, NOBODY, set()):
            with ops(roles) as (mod, asked):
                with self.assertRaises(FrappeThrow) as ctx:
                    mod.get_dashboard()
                self.assertIs(ctx.exception.exc, mod.frappe.PermissionError)
                self.assertEqual(asked, [])

    def test_it_is_a_rate_limited_get(self):
        with ops({"System Manager"}) as (mod, _):
            self.assertEqual(mod.get_dashboard._whitelist, {"methods": ["GET"]})
            self.assertEqual(mod.get_dashboard._rate, (60, 300))

    def test_the_response_is_plain_json_without_secrets(self):
        with ops({"System Manager"}) as (mod, _):
            text = json.dumps(mod.get_dashboard())
        self.assertNotRegex(text, r"ya29|token|secret|Bearer")


if __name__ == "__main__":
    unittest.main()
