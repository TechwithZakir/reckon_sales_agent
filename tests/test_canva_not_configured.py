"""Canva is optional. On a site with no Canva keys, page-load calls answer normally and nothing pops up (no bench)."""
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from canva_fakes import ADMIN, USER, FakeCanvaService, FrappeThrow, canva_api

from reckon_sales_agent.media.canva.ports import CanvaNotConfigured

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"


def unconfigured():
    def build():
        raise CanvaNotConfigured()
    return build


class NotConfiguredTests(unittest.TestCase):
    def run_api(self, roles=USER):
        ctx = canva_api(roles=roles)
        mod, svc, state = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        patcher = patch.object(mod, "default_canva_service", unconfigured())
        patcher.start()
        self.addCleanup(patcher.stop)
        return mod, svc, state

    def test_status_is_a_normal_not_configured_answer(self):
        mod, _, _ = self.run_api()
        out = mod.connection_status()
        self.assertEqual((out["configured"], out["connected"], out["state"], out["needs_reconnect"]),
                         (False, False, "not_connected", False))
        self.assertIn("not set up", out["message"])
        self.assertNotIn("administrator", out["message"].lower())          # no scary instruction on a status check

    def test_status_does_not_throw_for_any_sales_agent_role(self):
        for roles in (USER, ADMIN):
            mod, _, _ = self.run_api(roles)
            self.assertFalse(mod.connection_status()["configured"])

    def test_list_designs_is_empty_not_an_error(self):
        mod, _, _ = self.run_api()
        self.assertEqual(mod.list_designs(), [])
        self.assertEqual(mod.list_designs("A1"), [])

    def test_real_actions_give_one_clean_plain_validation_error(self):
        mod, _, _ = self.run_api(ADMIN)
        for fn, args in ((mod.start_oauth, ()), (mod.disconnect, ()), (mod.edit_in_canva, ("A1", 1)),
                         (mod.get_edit_link, ("CD-1",)), (mod.bring_back, ("CD-1", "png"))):
            with self.assertRaises(FrappeThrow) as ctx:
                fn(*args)
            self.assertIs(ctx.exception.exc, mod.frappe.ValidationError, fn.__name__)
            self.assertIn("Canva is not set up on this site yet", str(ctx.exception.args[0]))

    def test_oauth_callback_redirects_with_the_plain_words(self):
        mod, _, _ = self.run_api(ADMIN)
        out = mod.oauth_callback(code="c", state="s")
        self.assertEqual(out.status, 302)
        self.assertIn("canva_error=", out.headers["Location"])

    def test_configured_path_is_unchanged_and_company_scoped(self):
        svc = FakeCanvaService()
        svc.connected["Acme"] = "connected"
        with canva_api(svc) as (mod, service, _):
            out = mod.connection_status()
            self.assertEqual((out["configured"], out["connected"], out["state"]), (True, True, "connected"))
            self.assertEqual(service.calls, [("status", "Acme")])
            self.assertEqual(mod.list_designs(), [])
        with canva_api(svc, company="Beta") as (mod, service, _):
            out = mod.connection_status()
            self.assertEqual((out["configured"], out["connected"]), (True, False))
            self.assertEqual([c for c in service.calls if c[1] == "Beta"], [("status", "Beta")])
            self.assertFalse([c for c in service.calls if c[1] == "Beta" and c[0] != "status"])

    def test_other_service_errors_are_still_reported_not_hidden(self):
        from reckon_sales_agent.contracts import ProviderUnavailable
        svc = FakeCanvaService()
        svc.fail = ProviderUnavailable("Canva is down.")
        with canva_api(svc) as (mod, _, _):
            with self.assertRaises(FrappeThrow):
                mod.connection_status()


class SourceRuleTests(unittest.TestCase):
    def test_site_config_check_never_calls_frappe_throw(self):
        source = (APP / "media" / "canva" / "frappe_ports.py").read_text(encoding="utf-8")
        self.assertNotIn("frappe.throw", source)
        self.assertIn("raise CanvaNotConfigured()", source)

    def test_page_load_calls_are_quiet_and_hide_canva_when_not_set_up(self):
        js = (APP / "public" / "js" / "rsa_canva.js").read_text(encoding="utf-8")
        self.assertIn("silent: true", js)
        self.assertIn('quiet("connection_status")', js)
        self.assertIn('quiet("list_designs")', js)
        self.assertIn("s.configured === false", js)
        self.assertNotRegex(js, re.compile(r'const load = \(\) => call\("(connection_status|list_designs)"'))


if __name__ == "__main__":
    unittest.main()
