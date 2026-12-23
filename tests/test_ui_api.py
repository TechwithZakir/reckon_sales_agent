"""Server side of the Media Studio screens: job list, carousel, variations, Brand screen, Approval Inbox, posting.

Stubbed Frappe, in-memory services. Checks permissions, plain errors, the Company never coming from the browser, and
the other streams' APIs (agent runs, posting) being optional."""
import json
import sys
import unittest

from media_fakes import ADMIN, MANAGER, USER, FakeMediaService, FrappeThrow, api

from reckon_sales_agent.contracts import MediaJobRef


class RichService(FakeMediaService):
    def list_jobs(self, company, user, limit=50, status=None):
        self._guard("list_jobs", company)
        return [{"job_id": "J1", "asset_type": "image", "status": "needs_review", "brief": "a banner", "estimated_cost": 0.04,
                 "actual_cost": 0.04, "created_at": "2026-12-13", "asset": "A1", "secret": "x"}][:limit]

    def create_carousel(self, company, user, request, slide_count):
        self._guard("carousel", company)
        self.slide_count = slide_count
        return MediaJobRef(job_id="JOB-C", status="queued", estimated_cost=0.2, trace_id="t")

    def plan_carousel_preview(self, company, user, request, slide_count=5):
        return {"slides": [{"number": 1, "title": "Hello", "body": "Body", "image_brief": "internal"}], "estimated_cost": 0.2}

    def create_variation(self, company, user, asset, change_request, idempotency_key=None):
        self._guard("variation", company)
        self.variation = (asset, change_request)
        return MediaJobRef(job_id="JOB-V", status="queued", trace_id="t")


def err(test, fn, *a, **k):
    with test.assertRaises(FrappeThrow) as ctx:
        fn(*a, **k)
    return ctx.exception


class JobListTests(unittest.TestCase):
    def test_the_server_list_is_filtered_to_known_plain_fields(self):
        with api(service=RichService()) as (mod, _s, _):
            out = mod.list_jobs()
            self.assertTrue(out["available"])
            self.assertEqual(out["jobs"][0]["asset"], "A1")
            self.assertNotIn("secret", out["jobs"][0])

    def test_a_service_without_a_list_says_so_and_a_bad_status_is_refused(self):
        with api() as (mod, _s, _):
            self.assertEqual(mod.list_jobs(), {"available": False, "jobs": []})
            self.assertIn("status", err(self, mod.list_jobs, status="x").message)

    def test_it_is_a_get_and_takes_no_company(self):
        with api() as (mod, _s, _):
            self.assertEqual(mod.list_jobs._whitelist.get("methods"), ["GET"])
            self.assertNotIn("company", mod.list_jobs.__code__.co_varnames[: mod.list_jobs.__code__.co_argcount])


class CarouselAndVariationTests(unittest.TestCase):
    def test_the_slide_count_is_checked_and_passed_on(self):
        svc = RichService()
        with api(service=svc) as (mod, _s, _):
            self.assertEqual(mod.create_carousel("A cooking oil set", slide_count=7)["job_id"], "JOB-C")
            self.assertEqual(svc.slide_count, 7)
            self.assertIn("between 2 and 10", err(self, mod.create_carousel, "A cooking oil set", slide_count=1).message)
            self.assertIn("between 2 and 10", err(self, mod.create_carousel, "A cooking oil set", slide_count=11).message)

    def test_the_preview_shows_only_titles_and_words(self):
        with api(service=RichService()) as (mod, _s, _):
            out = mod.preview_carousel("A cooking oil set")
            self.assertEqual(out["slides"], [{"number": 1, "title": "Hello", "body": "Body"}])

    def test_a_variation_needs_a_change_and_a_real_name(self):
        svc = RichService()
        with api(service=svc) as (mod, _s, _):
            self.assertEqual(mod.create_variation("A1", "make it blue")["job_id"], "JOB-V")
            self.assertEqual(svc.variation, ("A1", "make it blue"))
            err(self, mod.create_variation, "A1", "x")
            err(self, mod.create_variation, "../../x", "make it blue")

    def test_writers_are_post_and_rate_limited(self):
        with api() as (mod, _s, _):
            for name in ("create_carousel", "create_variation", "preview_carousel", "save_brand_profile"):
                self.assertEqual(getattr(mod, name)._whitelist.get("methods"), ["POST"], name)
                self.assertTrue(hasattr(getattr(mod, name), "_rate"), name)

    def test_the_cost_check_passes_budget_facts_and_hides_service_names(self):
        svc = RichService()
        svc.estimate = {"available": True, "estimated_cost": 0.2, "per_item": [{"label": "Slide 1", "provider": "openai", "model": "m", "unit_cost": 0.04}],
                        "remaining_budget": 3.0, "within_budget": False}
        with api(service=svc) as (mod, _s, _):
            out = mod.estimate_cost("A cooking oil set")
            self.assertEqual(out["items"], [{"label": "Slide 1", "unit_cost": 0.04}])
            self.assertIs(out["within_budget"], False)
            self.assertNotIn("openai", json.dumps(out))


class BrandTests(unittest.TestCase):
    def setup(self, mod, store):
        mod._read_brand = lambda company: store.get(company)
        mod._business_logo_available = lambda company: False
        mod._write_brand = lambda company, values: store.__setitem__(company, {**store.get(company, {}), **values})
        mod._provider_choices = lambda: [{"key": "openai", "label": "OpenAI"}, {"key": "fake", "label": "Test"}]

    def test_anyone_can_read_and_only_managers_can_save(self):
        store = {}
        with api(roles=USER) as (mod, _s, _):
            self.setup(mod, store)
            got = mod.get_brand_profile()
            self.assertFalse(got["can_edit"])
            self.assertEqual(got["provider_choices"][0]["key"], "openai")
            self.assertIn("admin or manager", err(self, mod.save_brand_profile, brand_name="x").message)
        self.assertEqual(store, {})

    def test_a_manager_saves_checked_values_and_the_logo_comes_from_an_approved_picture(self):
        store, svc = {}, FakeMediaService()
        svc.add_asset("Acme", "LOGO", status="approved")
        with api(service=svc, roles=MANAGER) as (mod, _s, _):
            self.setup(mod, store)
            out = mod.save_brand_profile(brand_name="Acme Oils", colours=json.dumps(["#112233", "#AABBCC"]), tone="warm",
                                         do_rules=json.dumps(["Use short words"]), logo_asset="LOGO", logo_position="top_left",
                                         logo_scale_pct=20, logo_margin_pct=4, monthly_media_budget="25",
                                         allowed_providers=json.dumps(["openai"]), logo_required=1)
            row = store["Acme"]
            self.assertEqual(row["logo_drive_file_id"], "DRIVEID-SECRET")
            self.assertEqual((row["colours"], row["allowed_providers"], row["monthly_media_budget"]), ("#112233\n#AABBCC", "openai", 25.0))
            self.assertTrue(out["logo_set"])
            self.assertNotIn("DRIVEID-SECRET", json.dumps(out))   # the browser never gets a Drive id

    def test_bad_values_are_refused_in_plain_words_and_nothing_is_written(self):
        store, svc = {}, FakeMediaService()
        svc.add_asset("Acme", "PENDING", status="pending_approval")
        with api(service=svc, roles=ADMIN) as (mod, _s, _):
            self.setup(mod, store)
            for kwargs, word in (({"colours": json.dumps(["red"])}, "#1A2B3C"), ({"colours": json.dumps(["#112233"] * 9)}, "at most 8"),
                                 ({"logo_position": "middle"}, "position"), ({"logo_scale_pct": 90}, "5 to 50"),
                                 ({"allowed_providers": json.dumps(["evil"])}, "list"), ({"logo_asset": "PENDING"}, "approved"),
                                 ({"monthly_media_budget": "abc"}, "numbers"), ({"monthly_media_budget": -1}, "zero")):
                self.assertIn(word, err(self, mod.save_brand_profile, **kwargs).message, kwargs)
            self.assertEqual(store, {})

    def test_the_logo_can_be_removed(self):
        store = {"Acme": {"logo_drive_file_id": "X"}}
        with api(roles=ADMIN) as (mod, _s, _):
            self.setup(mod, store)
            mod.save_brand_profile(clear_logo=1)
            self.assertEqual(store["Acme"]["logo_drive_file_id"], "")


class FakeRuns:
    """What stream S1's api_v1_agents is documented to offer."""

    def __init__(self):
        self.calls = []

    def list_executions(self, status=None, limit=50, start=0):
        return {"items": [{"name": "RUN-1", "objective": "Launch the pilot", "status": "waiting_approval",
                           "approval_action": "Send messages", "internal": "x"}], "count": 1, "start": start}

    def get_execution(self, execution_id):
        return {"name": execution_id, "status": "waiting_approval", "approval_fingerprint": "fp-1"}

    def resume_execution(self, execution_id, decision, fingerprint):
        self.calls.append((execution_id, decision, fingerprint))
        return {"name": execution_id, "status": "running"}


class FakePosts:
    def __init__(self):
        self.calls = []
        self.rows = {"POST-1": {"name": "POST-1", "status": "draft", "caption": "Hi", "channel": "LinkedIn"}}

    def create_publication(self, asset, revision, channel, caption, account="", link_url="", alt_text=""):
        self.calls.append(("create", asset, revision, channel, caption, account))
        return self.rows["POST-1"]

    def submit_publication(self, publication):
        self.calls.append(("submit", publication))
        return {**self.rows[publication], "status": "pending_approval"}

    def publish_now(self, publication):
        self.calls.append(("now", publication))
        return {**self.rows[publication], "status": "approved"}

    def schedule_publication(self, publication, scheduled_for):
        self.calls.append(("schedule", publication, scheduled_for))
        return {**self.rows[publication], "status": "scheduled"}

    def cancel_publication(self, publication):
        self.calls.append(("cancel", publication))
        return {**self.rows[publication], "status": "cancelled"}

    def list_publications(self, status=None, asset=None):
        return [{"name": "POST-9", "status": "pending_approval", "caption": "Hello", "channel": "LinkedIn", "asset": "A1", "secret": "x"}]


class InboxTests(unittest.TestCase):
    def load(self, stack, roles, runs=None, posts=None, service=None):
        svc = service or FakeMediaService()
        mod, _svc, state = stack.enter_context(api(service=svc, roles=roles))
        sys.modules.pop("reckon_sales_agent.api_v1_inbox", None)
        import reckon_sales_agent.api_v1_inbox as inbox

        inbox._agents_api = lambda: runs
        inbox._publish_api = lambda: posts
        self.addCleanup(sys.modules.pop, "reckon_sales_agent.api_v1_inbox", None)
        return inbox, svc

    def test_everything_waiting_is_listed_in_groups_and_only_for_managers(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            svc = FakeMediaService()
            svc.add_asset("Acme", "P1")
            svc.add_asset("Acme", "V1")
            svc.assets["V1"][1].asset_type = "video"
            svc.add_asset("Acme", "C1")
            svc.assets["C1"][1].extra["source"] = "canva"
            inbox, _ = self.load(stack, MANAGER, FakeRuns(), FakePosts(), svc)
            out = inbox.get_inbox()
            self.assertEqual([len(out[k]) for k in ("pictures", "videos", "canva", "runs", "posts")], [1, 1, 1, 1, 1])
            self.assertEqual(out["unavailable"], [])
            self.assertNotIn("internal", out["runs"][0])
            self.assertNotIn("secret", out["posts"][0])
            self.assertNotIn("DRIVEID-SECRET", json.dumps(out))
            self.assertEqual(inbox.get_inbox_count()["count"], 5)
        with ExitStack() as stack:
            inbox, _ = self.load(stack, USER)
            self.assertIn("admin or manager", err(self, inbox.get_inbox).message)
            self.assertEqual(inbox.get_inbox_count(), {"count": 0})

    def test_missing_sections_are_reported_not_fatal(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            inbox, _ = self.load(stack, MANAGER, None, None)
            out = inbox.get_inbox()
            self.assertEqual(sorted(out["unavailable"]), ["posts", "runs"])
            self.assertEqual(out["pictures"], [])

    def test_a_run_decision_reads_the_fingerprint_on_the_server(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            runs = FakeRuns()
            inbox, _ = self.load(stack, MANAGER, runs)
            inbox.decide_run("RUN-1", "approve")
            self.assertEqual(runs.calls, [("RUN-1", "approve", "fp-1")])
            self.assertIn("Say briefly why", err(self, inbox.decide_run, "RUN-1", "reject").message)
            self.assertIn("approve or reject", err(self, inbox.decide_run, "RUN-1", "maybe").message)
            params = inbox.decide_run.__code__.co_varnames[: inbox.decide_run.__code__.co_argcount]
            self.assertNotIn("fingerprint", params)

    def test_a_run_that_moved_on_is_not_approved(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            runs = FakeRuns()
            runs.get_execution = lambda i: {"name": i, "status": "running", "approval_fingerprint": "fp"}
            inbox, _ = self.load(stack, ADMIN, runs)
            self.assertIn("no longer waiting", err(self, inbox.decide_run, "RUN-1", "approve").message)
            self.assertEqual(runs.calls, [])

    def test_a_member_prepares_a_post_that_waits_and_a_manager_approves_it(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            posts = FakePosts()
            inbox, _ = self.load(stack, USER, posts=posts)
            out = inbox.publish_asset("A1", 1, "LinkedIn", "Hi there")
            self.assertEqual(out["status"], "pending_approval")
            self.assertEqual([c[0] for c in posts.calls], ["create", "submit"])
            self.assertIn("admin or manager", err(self, inbox.decide_publication, "POST-1", "approve").message)
        with ExitStack() as stack:
            posts = FakePosts()
            inbox, _ = self.load(stack, MANAGER, posts=posts)
            self.assertEqual(inbox.publish_asset("A1", 1, "LinkedIn", "Hi there")["status"], "approved")
            self.assertEqual([c[0] for c in posts.calls], ["create", "now"])
            posts.calls.clear()
            self.assertEqual(inbox.publish_asset("A1", 1, "LinkedIn", "Hi", scheduled_for="2030-01-01 09:00:00")["status"], "scheduled")
            self.assertEqual(posts.calls[-1], ("schedule", "POST-1", "2030-01-01 09:00"))
            self.assertEqual(posts.calls[0][3:], ("LinkedIn", "Hi", ""))  # caption and account are not swapped
            self.assertEqual(inbox.decide_publication("POST-1", "reject")["status"], "cancelled")

    def test_post_input_is_checked_in_plain_words(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            posts = FakePosts()
            inbox, _ = self.load(stack, MANAGER, posts=posts)
            for kwargs, word in (({"channel": "Twitter"}, "Choose where to post"), ({"caption": " "}, "post text"),
                                 ({"revision": 0}, "version"), ({"asset": "../x"}, "Choose")):
                args = {"asset": "A1", "revision": 1, "channel": "LinkedIn", "caption": "Hi", **kwargs}
                self.assertIn(word, err(self, inbox.publish_asset, **args).message, kwargs)
            self.assertEqual(posts.calls, [])

    def test_posting_is_off_until_the_posting_service_exists(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            inbox, _ = self.load(stack, USER)
            self.assertEqual(inbox.list_posts(), {"available": False, "posts": []})
            self.assertIn("not available", err(self, inbox.publish_asset, "A1", 1, "LinkedIn", "Hi").message)

    def test_no_endpoint_takes_a_company_and_methods_are_declared(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            inbox, _ = self.load(stack, MANAGER)
            for name in ("get_inbox", "get_inbox_count", "decide_run", "publish_asset", "decide_publication", "list_posts"):
                fn = getattr(inbox, name)
                self.assertIn("methods", fn._whitelist, name)
                self.assertFalse({"company", "tenant", "tenant_id"} & set(fn.__code__.co_varnames[: fn.__code__.co_argcount]), name)
            self.assertEqual(inbox.publish_asset._whitelist["methods"], ["POST"])
            self.assertEqual(inbox.get_inbox._whitelist["methods"], ["GET"])


class PickerConfigTests(unittest.TestCase):
    def test_only_public_values_are_returned_and_nothing_when_unset(self):
        # api_v1_drive imports Frappe-bound helpers lazily; here the source is checked for what it may return.
        from pathlib import Path
        src = (Path(__file__).parents[1] / "reckon_sales_agent" / "api_v1_drive.py").read_text(encoding="utf-8")
        body = src.split("def get_picker_config(")[1].split("\ndef ")[0].split("\n@frappe")[0]
        body = body.split('"""')[2]  # the code, without the explanation
        self.assertIn("google_picker_key", body)
        self.assertNotIn("client_secret", body)
        self.assertNotIn("refresh", body)
        self.assertNotIn("access_token", body)
        self.assertIn('methods=["GET"]', src.split("def get_picker_config(")[0][-120:])
        self.assertIn("_require_manager()", body)


class VersionsTests(unittest.TestCase):
    class Versioned(FakeMediaService):
        def open_asset(self, company, user, asset, revision=None):
            self.opened = revision
            return super().open_asset(company, user, asset)

    def test_versions_are_listed_newest_first_without_a_service_list(self):
        svc = self.Versioned()
        with api(service=svc) as (mod, s, _):
            s.add_asset("Acme", "A1", status="approved", revision=3)
            out = mod.get_versions("A1")
            self.assertEqual(out["current"], 3)
            self.assertEqual([v["revision"] for v in out["versions"]], [3, 2, 1])
            self.assertEqual(mod.get_versions._whitelist["methods"], ["GET"])

    def test_an_older_version_can_be_opened_and_a_bad_number_is_refused(self):
        svc = self.Versioned()
        with api(service=svc) as (mod, s, _):
            s.add_asset("Acme", "A1", status="approved", revision=2)
            mod.asset_file("A1", 0, 1)
            self.assertEqual(svc.opened, 1)
            self.assertIn("version", err(self, mod.asset_file, "A1", 0, "abc").message)

    def test_another_company_cannot_list_versions(self):
        svc = self.Versioned()
        with api(service=svc) as (mod, s, _):
            s.add_asset("Other", "B1", status="approved", revision=2)
            err(self, mod.get_versions, "B1")


class UsageOverviewTests(unittest.TestCase):
    def test_a_manager_sees_plain_money_and_no_provider_names(self):
        with api(roles=MANAGER) as (mod, _s, _):
            mod._read_brand = lambda company: {"monthly_media_budget": 10}
            mod._usage_overview = lambda company, period, limit: {
                "total_counted": 2.5, "remaining": 7.5, "actual": 2.0, "reserved_estimate": 0.5, "images": 4,
                "by_category": {"image": 2.0, "video": 0.5}, "by_provider": {"secretvendor": 2.5}}
            out = mod.get_usage_overview("2026-12")
            self.assertEqual((out["spent"], out["remaining"], out["monthly_limit"]), (2.5, 7.5, 10.0))
            self.assertEqual({k["kind"] for k in out["by_kind"]}, {"image", "video"})
            self.assertNotIn("secretvendor", json.dumps(out))
            self.assertIn("month", err(self, mod.get_usage_overview, "December").message)
            self.assertEqual(mod.get_usage_overview._whitelist["methods"], ["GET"])

    def test_an_ordinary_user_is_refused(self):
        with api(roles=USER) as (mod, _s, _):
            err(self, mod.get_usage_overview, "2026-12")


if __name__ == "__main__":
    unittest.main()
