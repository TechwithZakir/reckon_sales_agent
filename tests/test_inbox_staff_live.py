"""Live inbox events reach platform staff working in that Company, not only the tenant team (no bench)."""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.agents import inbox_events  # noqa: E402

ROLES = {"admin.staff@x": ["System Manager"], "vendor@x": ["Reckon Vendor Superuser"], "tenant.sm@x": ["System Manager"],
         "off.staff@x": ["System Manager"], "other.co@x": ["System Manager"]}
ENABLED = {"Administrator", "admin.staff@x", "vendor@x", "tenant.sm@x", "other.co@x", "team@x"}
DEFAULT_CO = {"Administrator": "Acme", "admin.staff@x": "Acme", "vendor@x": "Acme", "tenant.sm@x": "Acme",
              "off.staff@x": "Acme", "other.co@x": "Other"}
ASSIGN = [{"user": "team@x", "company": "Acme"}, {"user": "tenant.sm@x", "company": "Acme"}]


def _get_all(doctype, filters=None, pluck=None, limit=None):
    f = filters or {}
    if doctype == "Has Role":
        return [u for u, roles in ROLES.items() if set(roles) & set(f["role"][1])]
    if doctype == "User":
        return [u for u in f["name"][1] if u in ENABLED]
    if doctype == "Tenant User Assignment":
        rows = ASSIGN
        if "company" in f:
            rows = [r for r in rows if r["company"] == f["company"]]
        if "user" in f:
            rows = [r for r in rows if r["user"] in f["user"][1]]
        return [r["user"] for r in rows]
    raise AssertionError(doctype)


def fake_frappe(published):
    fr = types.ModuleType("frappe")
    fr.get_all = _get_all
    fr.db = types.SimpleNamespace(exists=lambda *a, **k: True)
    fr.defaults = types.SimpleNamespace(get_user_default=lambda key, user=None: DEFAULT_CO.get(user))
    fr.publish_realtime = lambda event, data, user=None, after_commit=False: published.append((event, user, data))
    fr.log_error = lambda **k: None
    return fr


class StaffRecipientTests(unittest.TestCase):
    def test_team_and_staff_of_that_company_get_the_event(self):
        published = []
        with patch.dict(sys.modules, {"frappe": fake_frappe(published)}):
            inbox_events.notify_inbox("Acme", "P-1")
        users = sorted(u for _, u, _ in published)
        self.assertEqual(users, ["Administrator", "admin.staff@x", "team@x", "tenant.sm@x", "vendor@x"])
        self.assertNotIn("off.staff@x", users)  # disabled
        self.assertNotIn("other.co@x", users)   # works in another Company
        self.assertEqual({e for e, _, _ in published}, {"rsa_inbox"})
        self.assertEqual(published[0][2], {"company": "Acme", "prospect": "P-1"})  # no message text in the event

    def test_a_tenant_login_is_never_counted_as_staff(self):
        with patch.dict(sys.modules, {"frappe": fake_frappe([])}):
            self.assertNotIn("tenant.sm@x", inbox_events.staff_for("Acme"))

    def test_a_failed_staff_lookup_still_reaches_the_team(self):
        published = []
        fr = fake_frappe(published)
        real = fr.get_all
        fr.get_all = lambda doctype, **k: (_ for _ in ()).throw(RuntimeError("boom")) if doctype == "Has Role" else real(doctype, **k)
        with patch.dict(sys.modules, {"frappe": fr}):
            inbox_events.notify_inbox("Acme")
        self.assertEqual(sorted(u for _, u, _ in published), ["team@x", "tenant.sm@x"])


if __name__ == "__main__":
    unittest.main()
