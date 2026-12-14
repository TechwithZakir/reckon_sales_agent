"""Media Studio API: permissions, Company scoping, validation, plain errors, rate limit, approval flow (no bench)."""
import json
import re
import unittest
from pathlib import Path

from media_fakes import ADMIN, MANAGER, NOBODY, USER, FakeMediaService, FrappeThrow, api

from reckon_sales_agent.contracts import ProviderUnavailable, SalesAgentError


def throws(test, exc_name, fn, *a, **k):
    with test.assertRaises(FrappeThrow) as ctx:
        fn(*a, **k)
    return ctx.exception


class CreateGenerationTests(unittest.TestCase):
    def test_a_valid_brief_starts_a_job_for_the_server_resolved_company(self):
        with api(company="Acme") as (mod, svc, _):
            out = mod.create_generation("A bright banner for cooking oil", reference_asset_ids=json.dumps(["A1"]))
            self.assertEqual(out["job_id"], "JOB-1")
            self.assertEqual(svc.calls[0], ("create", "Acme"))
            self.assertEqual(svc.last_request.language, "English")
            self.assertEqual(svc.last_request.reference_asset_ids, ["A1"])

    def test_no_endpoint_takes_a_company_from_the_browser(self):
        with api() as (mod, _, _):
            import inspect

            for name in ("create_generation", "estimate_cost", "get_job", "cancel_job", "list_assets", "get_asset",
                         "decide_approval", "asset_file", "approval_inbox"):
                params = inspect.signature(getattr(mod, name)).parameters
                self.assertFalse({"company", "tenant", "tenant_id"} & set(params), name)

    def test_people_without_a_sales_agent_role_are_refused_before_anything_runs(self):
        with api(roles=NOBODY) as (mod, svc, _):
            err = throws(self, "PermissionError", mod.create_generation, "A bright banner")
            self.assertIs(err.exc, mod.frappe.PermissionError)
            self.assertEqual(svc.calls, [])

    def test_the_brief_is_validated_with_plain_words(self):
        with api() as (mod, svc, _):
            self.assertIn("few words", throws(self, "v", mod.create_generation, "hi").message)
            self.assertIn("under 4,000", throws(self, "v", mod.create_generation, "x" * 4001).message)
            self.assertIn("Choose the language", throws(self, "v", mod.create_generation, "a banner", language="French").message)
            self.assertIn("Choose the shape", throws(self, "v", mod.create_generation, "a banner", aspect_ratio="3:2").message)
            self.assertIn("budget", throws(self, "v", mod.create_generation, "a banner", budget_limit="abc").message)
            self.assertIn("budget", throws(self, "v", mod.create_generation, "a banner", budget_limit=-1).message)
            self.assertIn("at most 6", throws(self, "v", mod.create_generation, "a banner",
                                              reference_asset_ids=json.dumps([f"A{i}" for i in range(7)])).message)
            self.assertEqual(svc.calls, [])

    def test_odd_record_names_are_refused(self):
        with api() as (mod, svc, _):
            throws(self, "v", mod.create_generation, "a banner", campaign="x'; drop table")
            throws(self, "v", mod.create_generation, "a banner", reference_asset_ids=json.dumps(["../../etc/passwd"]))
            self.assertEqual(svc.calls, [])

    def test_validation_messages_show_no_codes_or_python_words(self):
        with api() as (mod, _, _):
            for kwargs in ({"brief": "hi"}, {"brief": "a banner", "language": "x"}, {"brief": "a banner", "asset_type": "gif"}):
                text = throws(self, "v", mod.create_generation, **kwargs).message
                self.assertNotRegex(text, r"pydantic|literal|Input should|\bstring_|\d{3}")

    def test_the_rate_limit_is_set_on_the_expensive_endpoints(self):
        with api() as (mod, _, _):
            self.assertEqual(mod.create_generation._rate, (30, 3600))
            self.assertEqual(mod.estimate_cost._rate, (120, 3600))

    def test_writers_are_post_only_and_readers_get_only(self):
        with api() as (mod, _, _):
            for name in ("create_generation", "estimate_cost", "cancel_job", "decide_approval"):
                self.assertEqual(getattr(mod, name)._whitelist.get("methods"), ["POST"], name)
            for name in ("get_job", "list_assets", "get_asset", "asset_file", "approval_inbox"):
                self.assertEqual(getattr(mod, name)._whitelist.get("methods"), ["GET"], name)


class EstimateTests(unittest.TestCase):
    def test_the_cost_is_shown_before_anything_is_made(self):
        with api() as (mod, svc, _):
            self.assertEqual(mod.estimate_cost("A bright banner"), {"available": True, "estimated_cost": 0.04, "items": []})
            self.assertEqual([c[0] for c in svc.calls], ["estimate"])  # nothing was created

    def test_a_service_without_an_estimate_says_so(self):
        class Bare(FakeMediaService):
            estimate_cost = None

        with api(service=Bare()) as (mod, _, _):
            self.assertEqual(mod.estimate_cost("A bright banner")["available"], False)


class ErrorTests(unittest.TestCase):
    def test_a_typed_error_shows_only_its_plain_text(self):
        svc = FakeMediaService()
        svc.fail = ProviderUnavailable("The picture service is busy. Try again in a minute.", detail="HTTP 503 key=sk-secret")
        with api(service=svc) as (mod, _, _):
            err = throws(self, "v", mod.create_generation, "A bright banner")
            self.assertEqual(err.message, "The picture service is busy. Try again in a minute.")
            self.assertIs(err.exc, mod.frappe.ValidationError)
            self.assertNotIn("sk-secret", err.message)

    def test_a_permission_error_is_a_permission_error(self):
        with api() as (mod, _, _):
            err = throws(self, "p", mod.get_job, "JOB-404")
            self.assertIs(err.exc, mod.frappe.PermissionError)
            self.assertEqual(err.message, "You do not have access to that record.")

    def test_unexpected_errors_are_not_swallowed_into_text(self):
        svc = FakeMediaService()
        svc.fail = RuntimeError("boom")
        with api(service=svc) as (mod, _, _):
            with self.assertRaises(RuntimeError):
                mod.create_generation("A bright banner")


class CrossTenantTests(unittest.TestCase):
    def test_another_companys_records_are_refused_the_same_way_as_missing_ones(self):
        svc = FakeMediaService()
        svc.add_asset("Other", "FOREIGN")
        svc.jobs["JOB-X"] = ("Other", {"job_id": "JOB-X", "status": "queued"})
        with api(service=svc, company="Acme", roles=ADMIN) as (mod, _, _):
            for fn, arg in ((mod.get_asset, "FOREIGN"), (mod.get_job, "JOB-X"), (mod.cancel_job, "JOB-X")):
                self.assertIs(throws(self, "p", fn, arg).exc, mod.frappe.PermissionError)
            self.assertIs(throws(self, "p", mod.decide_approval, "FOREIGN", 1, "approve").exc, mod.frappe.PermissionError)
            self.assertIs(throws(self, "p", mod.asset_file, "FOREIGN").exc, mod.frappe.PermissionError)
            self.assertEqual(mod.list_assets(), [])
            self.assertEqual(mod.approval_inbox(), [])


class AssetViewTests(unittest.TestCase):
    def test_lists_never_carry_the_drive_id_or_media(self):
        svc = FakeMediaService()
        svc.add_asset("Acme", "A1", status="approved")
        with api(service=svc) as (mod, _, _):
            rows = mod.list_assets(approval_status="approved", limit="500")
            self.assertEqual(len(rows), 1)
            blob = json.dumps(rows) + json.dumps(mod.get_asset("A1"))
            self.assertNotIn("DRIVEID-SECRET", blob)
            self.assertNotIn("drive_file_id", blob)

    def test_filters_and_limits_are_checked(self):
        with api() as (mod, svc, _):
            throws(self, "v", mod.list_assets, approval_status="whatever")
            mod.list_assets(limit="abc")
            mod.list_assets(limit=100000)
            self.assertTrue(all(c[0] == "list" for c in svc.calls))

    def test_a_job_shows_only_known_plain_fields(self):
        svc = FakeMediaService()
        with api(service=svc) as (mod, _, _):
            job = mod.get_job(mod.create_generation("A bright banner")["job_id"])
            self.assertNotIn("internal_token", job)
            self.assertEqual(job["status"], "queued")


class ApprovalFlowTests(unittest.TestCase):
    def setUp(self):
        self.svc = FakeMediaService()
        self.svc.add_asset("Acme", "A1", status="pending_approval", revision=2)

    def test_a_plain_user_cannot_decide(self):
        with api(service=self.svc, roles=USER) as (mod, svc, _):
            err = throws(self, "p", mod.decide_approval, "A1", 2, "approve")
            self.assertIs(err.exc, mod.frappe.PermissionError)
            self.assertIs(throws(self, "p", mod.approval_inbox).exc, mod.frappe.PermissionError)
            self.assertEqual(svc.assets["A1"][1].approval_status, "pending_approval")

    def test_a_manager_sees_the_inbox_and_approves_a_revision(self):
        with api(service=self.svc, roles=MANAGER) as (mod, svc, _):
            self.assertEqual([a["name"] for a in mod.approval_inbox()], ["A1"])
            out = mod.decide_approval("A1", 2, "approve", "Looks good")
            self.assertEqual(out["approval_status"], "approved")
            self.assertEqual(svc.last_decision, ("approve", "Looks good"))
            self.assertEqual(mod.approval_inbox(), [])

    def test_a_rejection_needs_a_reason_and_is_recorded(self):
        with api(service=self.svc, roles=ADMIN) as (mod, svc, _):
            self.assertIn("why", throws(self, "v", mod.decide_approval, "A1", 2, "reject", "  ").message)
            out = mod.decide_approval("A1", 2, "reject", "Wrong colours")
            self.assertEqual(out["approval_status"], "rejected")
            self.assertEqual(svc.last_decision, ("reject", "Wrong colours"))

    def test_a_stale_version_is_refused_in_plain_words(self):
        with api(service=self.svc, roles=ADMIN) as (mod, _, _):
            err = throws(self, "v", mod.decide_approval, "A1", 1, "approve")
            self.assertIn("newer version", err.message)

    def test_decision_and_version_are_validated(self):
        with api(service=self.svc, roles=ADMIN) as (mod, svc, _):
            throws(self, "v", mod.decide_approval, "A1", 2, "publish")
            throws(self, "v", mod.decide_approval, "A1", 0, "approve")
            throws(self, "v", mod.decide_approval, "A1", "x", "approve")
            throws(self, "v", mod.decide_approval, "A1", 2, "approve", "c" * 1001)
            self.assertEqual([c for c in svc.calls if c[0] == "decide"], [])

    def test_the_api_never_publishes_or_sends_anything(self):
        src = (Path(__file__).parents[1] / "reckon_sales_agent" / "api_v1_media.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"publish|send_message|frappe\.sendmail|File\b|save_file", src))


class SourceStyleTests(unittest.TestCase):
    def test_every_endpoint_checks_the_role_before_touching_the_service(self):
        with api() as (mod, _, _):
            import inspect

            for name in ("create_generation", "estimate_cost", "get_job", "cancel_job", "list_assets", "get_asset",
                         "decide_approval", "asset_file", "approval_inbox"):
                body = inspect.getsource(getattr(mod, name))
                first_guard = min(body.find("_require_user()"), body.find("_require_manager()")) \
                    if "_require_user()" in body and "_require_manager()" in body else \
                    max(body.find("_require_user()"), body.find("_require_manager()"))
                self.assertGreater(first_guard, -1, name)
                self.assertLess(first_guard, body.find("default_media_service()") if "default_media_service()" in body else 10**9, name)

    def test_the_error_type_is_importable(self):
        self.assertTrue(issubclass(ProviderUnavailable, SalesAgentError))


if __name__ == "__main__":
    unittest.main()
