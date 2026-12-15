"""Hand-off to campaigns: pure planning, the data-protection stop in eligibility, and the API guards."""
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))


def fake_frappe(roles):
    f = types.ModuleType("frappe")
    f.PermissionError = type("PermissionError", (Exception,), {})
    f.DoesNotExistError = type("DoesNotExistError", (Exception,), {})
    f.session = types.SimpleNamespace(user="u@x.example")
    f.get_roles = lambda: roles
    f._ = lambda s: s
    f.whitelist = lambda **kw: (lambda fn: fn)

    def throw(msg, exc=Exception):
        raise exc(msg)

    f.throw = throw
    return f


class PureTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(sys.modules, {"frappe": fake_frappe([]), "frappe.utils": types.SimpleNamespace(nowdate=lambda: "2026-12-15")})
        p.start()
        self.addCleanup(p.stop)
        sys.modules.pop("reckon_sales_agent.campaigns.handoff", None)
        self.addCleanup(sys.modules.pop, "reckon_sales_agent.campaigns.handoff", None)
        self.h = importlib.import_module("reckon_sales_agent.campaigns.handoff")

    def test_clean_names(self):
        self.assertEqual(self.h.clean_names(["a", " a ", "", None, "b"]), ["a", "b"])
        self.assertEqual(len(self.h.clean_names([f"p{i}" for i in range(500)])), self.h.MAX_PER_CALL)
        self.assertEqual(self.h.clean_names(None), [])

    def test_plan_entry(self):
        self.assertEqual(self.h.plan_entry(True, True, "x")["action"], "skip")
        self.assertEqual(self.h.plan_entry(False, True, "x")["action"], "add")
        self.assertEqual(self.h.plan_entry(False, False, "no")["action"], "add_ineligible")
        # a member saved as not eligible becomes active once the person qualifies (e.g. after approval)
        self.assertEqual(self.h.plan_entry(True, True, "x", "Ineligible")["action"], "reactivate")
        self.assertEqual(self.h.plan_entry(True, False, "no", "Ineligible")["action"], "skip")
        self.assertEqual(self.h.plan_entry(True, True, "x", "Active")["action"], "skip")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.roles = ["Reckon Sales Agent User"]
        f = fake_frappe(None)
        f.get_roles = lambda: self.roles
        tenant = types.ModuleType("reckon_sales_agent.tenant")
        tenant.current_company = lambda: "Acme"
        handoff = types.ModuleType("reckon_sales_agent.campaigns.handoff")
        self.calls = []
        handoff.clean_names = lambda n: [x for x in n if x]
        handoff.preview = lambda *a: self.calls.append(("preview", a)) or []
        handoff.enroll = lambda *a: self.calls.append(("enroll", a)) or {"added": 0}
        p = mock.patch.dict(sys.modules, {"frappe": f, "reckon_sales_agent.tenant": tenant,
                                          "reckon_sales_agent.campaigns.handoff": handoff})
        p.start()
        self.addCleanup(p.stop)
        sys.modules.pop("reckon_sales_agent.api_v1_handoff", None)
        self.addCleanup(sys.modules.pop, "reckon_sales_agent.api_v1_handoff", None)
        self.api = importlib.import_module("reckon_sales_agent.api_v1_handoff")
        self.f = f

    def test_viewer_can_preview_not_enroll(self):
        self.api.get_handoff_preview("C1", '["P1","P2"]')
        self.assertEqual(self.calls[-1], ("preview", ("Acme", "C1", ["P1", "P2"])))
        with self.assertRaises(self.f.PermissionError):
            self.api.hand_off_prospects("C1", ["P1"])

    def test_manager_enrolls_with_server_company(self):
        self.roles = ["Reckon Sales Agent Manager"]
        self.api.hand_off_prospects("C1", "P1,P2")
        self.assertEqual(self.calls[-1], ("enroll", ("Acme", "C1", ["P1", "P2"])))

    def test_guest_cannot_preview(self):
        self.roles = ["Guest"]
        with self.assertRaises(self.f.PermissionError):
            self.api.get_handoff_preview("C1", [])


if __name__ == "__main__":
    unittest.main()
