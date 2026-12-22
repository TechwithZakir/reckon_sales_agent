"""Canva API: permissions, Company scoping, validation, plain errors, no addresses leaked, rate limits (no bench)."""
import inspect
import unittest

from canva_fakes import (
    ADMIN,
    EDIT_URL,
    MANAGER,
    NOBODY,
    USER,
    FakeCanvaService,
    FrappeThrow,
    canva_api,
)

from reckon_sales_agent.contracts import ProviderUnavailable


def throws(test, fn, *a, **k):
    with test.assertRaises(FrappeThrow) as ctx:
        fn(*a, **k)
    return ctx.exception


def service_with_design(company="Acme"):
    svc = FakeCanvaService()
    svc.approved["A1"] = company
    return svc


class SafetyTests(unittest.TestCase):
    def test_no_endpoint_takes_a_company_from_the_browser(self):
        with canva_api() as (mod, _, _):
            for name in ("connection_status", "start_oauth", "oauth_callback", "disconnect", "edit_in_canva",
                         "get_edit_link", "bring_back", "list_designs"):
                params = inspect.signature(getattr(mod, name)).parameters
                self.assertFalse({"company", "tenant", "tenant_id", "user"} & set(params), name)

    def test_methods_match_what_the_page_uses(self):
        with canva_api() as (mod, _, _):
            for name in ("start_oauth", "disconnect", "edit_in_canva", "bring_back"):
                self.assertEqual(getattr(mod, name)._whitelist.get("methods"), ["POST"], name)
            for name in ("connection_status", "oauth_callback", "get_edit_link", "list_designs"):
                self.assertEqual(getattr(mod, name)._whitelist.get("methods"), ["GET"], name)

    def test_the_callback_is_not_open_to_guests(self):
        with canva_api() as (mod, _, _):
            self.assertFalse(mod.oauth_callback._whitelist.get("allow_guest"))

    def test_rate_limits_are_set_on_the_costly_endpoints(self):
        with canva_api() as (mod, _, _):
            self.assertEqual(mod.start_oauth._rate, (20, 300))
            self.assertEqual(mod.disconnect._rate, (20, 300))
            self.assertEqual(mod.edit_in_canva._rate, (30, 3600))
            self.assertEqual(mod.bring_back._rate, (20, 3600))
            self.assertEqual(mod.get_edit_link._rate, (120, 3600))


class PermissionTests(unittest.TestCase):
    def test_people_without_a_sales_agent_role_are_refused_before_anything_runs(self):
        with canva_api(roles=NOBODY) as (mod, svc, _):
            for fn, args in ((mod.connection_status, ()), (mod.edit_in_canva, ("A1", 1)), (mod.get_edit_link, ("CD-1",)),
                             (mod.list_designs, ()), (mod.start_oauth, ()), (mod.disconnect, ()),
                             (mod.bring_back, ("CD-1", "png"))):
                err = throws(self, fn, *args)
                self.assertIs(err.exc, mod.frappe.PermissionError)
            self.assertEqual(svc.calls, [])

    def test_plain_users_cannot_connect_disconnect_or_bring_back(self):
        with canva_api(roles=USER) as (mod, svc, _):
            for fn, args in ((mod.start_oauth, ()), (mod.disconnect, ()), (mod.bring_back, ("CD-1", "png"))):
                err = throws(self, fn, *args)
                self.assertIn("admin or manager", err.message)
            self.assertEqual(svc.calls, [])

    def test_managers_and_admins_can_connect_disconnect_and_bring_back(self):
        for roles in (ADMIN, MANAGER):
            svc = service_with_design()
            with canva_api(svc, roles=roles) as (mod, _, state):
                self.assertTrue(mod.start_oauth()["url"].startswith("https://www.canva.com/"))
                design = mod.edit_in_canva("A1", 1)["name"]
                self.assertEqual(mod.bring_back(design)["approval_status"], "pending_approval")
                self.assertEqual(mod.disconnect()["state"], "not_connected")
                self.assertGreaterEqual(state.get("commits", 0), 2)

    def test_any_sales_agent_user_can_see_status_and_open_their_own_designs(self):
        svc = service_with_design()
        with canva_api(svc, roles=USER) as (mod, _, _):
            self.assertEqual(mod.connection_status()["state"], "not_connected")
            design = mod.edit_in_canva("A1", 2)
            self.assertEqual((design["source_revision"], design["status"]), (2, "open"))
            self.assertEqual(mod.get_edit_link(design["name"])["edit_url"], EDIT_URL)
            self.assertEqual(len(mod.list_designs("A1")), 1)


class CrossTenantTests(unittest.TestCase):
    def test_another_companys_picture_or_design_looks_missing(self):
        svc = service_with_design("Other")
        svc.designs["CD-9"] = ("Other", None)
        with canva_api(svc, company="Acme", roles=MANAGER) as (mod, _, _):
            self.assertIs(throws(self, mod.edit_in_canva, "A1", 1).exc, mod.frappe.PermissionError)
            self.assertIs(throws(self, mod.get_edit_link, "CD-9").exc, mod.frappe.PermissionError)
            self.assertIs(throws(self, mod.bring_back, "CD-9", "png").exc, mod.frappe.PermissionError)

    def test_the_service_always_gets_the_server_resolved_company(self):
        svc = service_with_design("Acme")
        with canva_api(svc, company="Acme", roles=MANAGER) as (mod, _, _):
            mod.connection_status()
            mod.edit_in_canva("A1", 1)
            mod.list_designs()
            self.assertEqual({c for _, c in svc.calls}, {"Acme"})

    def test_designs_listed_belong_to_the_company_only(self):
        svc = service_with_design("Acme")
        svc.approved["B1"] = "Other"
        with canva_api(svc, company="Other", roles=MANAGER) as (mod, _, _):
            mod.edit_in_canva("B1", 1)
        with canva_api(svc, company="Acme", roles=MANAGER) as (mod, _, _):
            self.assertEqual(mod.list_designs(), [])


class ValidationTests(unittest.TestCase):
    def test_bad_names_revisions_and_formats_are_refused_in_plain_words(self):
        svc = service_with_design()
        with canva_api(svc, roles=MANAGER) as (mod, _, _):
            self.assertIn("Choose a picture", throws(self, mod.edit_in_canva, "x'; drop", 1).message)
            self.assertIn("Choose a picture", throws(self, mod.edit_in_canva, "../../etc", 1).message)
            self.assertIn("which version", throws(self, mod.edit_in_canva, "A1", 0).message)
            self.assertIn("which version", throws(self, mod.edit_in_canva, "A1", "abc").message)
            self.assertIn("Choose a design", throws(self, mod.get_edit_link, "").message)
            self.assertIn("PNG, JPG or MP4", throws(self, mod.bring_back, "CD-1", "pdf").message)
            self.assertIn("Choose a picture", throws(self, mod.list_designs, "a;b").message)
            self.assertEqual(svc.calls, [])

    def test_jpeg_is_accepted_as_jpg(self):
        svc = service_with_design()
        with canva_api(svc, roles=MANAGER) as (mod, _, _):
            design = mod.edit_in_canva("A1", 1)["name"]
            mod.bring_back(design, "JPEG")
            self.assertEqual(svc.last_format, "jpg")

    def test_service_errors_show_only_their_plain_text(self):
        svc = service_with_design()
        svc.fail = ProviderUnavailable("Canva is busy. Try again in a minute.", detail="429 secret-trace")
        with canva_api(svc, roles=MANAGER) as (mod, _, _):
            err = throws(self, mod.edit_in_canva, "A1", 1)
            self.assertEqual(err.message, "Canva is busy. Try again in a minute.")
            self.assertNotIn("secret", err.message)


class NothingLeaksTests(unittest.TestCase):
    def test_designs_never_carry_the_stored_address_and_only_the_link_call_returns_a_fresh_one(self):
        svc = service_with_design()
        with canva_api(svc, roles=USER) as (mod, _, _):
            created = mod.edit_in_canva("A1", 1)
            self.assertNotIn("edit_url", created)
            self.assertNotIn("canva_design_id", created)
            self.assertNotIn("edit_url", mod.list_designs()[0])
            self.assertEqual(mod.get_edit_link(created["name"])["edit_url"], EDIT_URL)

    def test_a_link_that_is_not_https_on_canva_is_never_passed_on(self):
        svc = service_with_design()
        with canva_api(svc, roles=USER) as (mod, _, _):
            name = mod.edit_in_canva("A1", 1)["name"]
            for bad in ("http://www.canva.com/x", "https://evil.example/canva.com", "javascript:alert(1)", "",
                        "https://canva.com.evil.example/x"):
                svc.edit_url = bad
                throws(self, mod.get_edit_link, name)

    def test_bring_back_drops_addresses_and_secrets_from_the_result(self):
        svc = service_with_design()
        with canva_api(svc, roles=MANAGER) as (mod, _, _):
            name = mod.edit_in_canva("A1", 1)["name"]
            out = mod.bring_back(name)
            self.assertEqual(set(out), {"asset", "revision", "approval_status"})

    def test_connection_status_has_only_plain_fields(self):
        with canva_api(roles=USER) as (mod, svc, _):
            svc.connected["Acme"] = "needs_reconnect"
            out = mod.connection_status()
            self.assertEqual(set(out), {"state", "account_label", "plan_hint", "needs_reconnect", "configured", "connected"})
            self.assertTrue(out["needs_reconnect"])

    def test_a_non_canva_sign_in_address_is_refused(self):
        svc = FakeCanvaService()
        svc.oauth_url = "https://evil.example/login"
        with canva_api(svc, roles=MANAGER) as (mod, _, _):
            throws(self, mod.start_oauth)


if __name__ == "__main__":
    unittest.main()
