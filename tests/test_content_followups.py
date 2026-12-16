"""Calendar move rules, library copy/delete permissions, idea moves and the picture request failure paths (fakes only)."""
import unittest

from content_world import ContentWorld

from reckon_sales_agent.content_studio import library, plan, templates
from reckon_sales_agent.content_studio import media_progress as mp
from reckon_sales_agent.contracts.errors import BudgetExceeded, ProviderRejected, SalesAgentError


class Base(unittest.TestCase):
    def setUp(self):
        self.w = ContentWorld()
        self.addCleanup(self.w.cleanup)
        self.svc, self.d = self.w.svc, self.w.deps

    def code(self, fn, *a, **k):
        with self.assertRaises(SalesAgentError) as ctx:
            fn(*a, **k)
        return ctx.exception.code

    def scheduled(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        self.svc.schedule_item("acme", "mgr@acme", name, self.w.later())
        return name


class CalendarMoveTests(Base):
    def test_a_move_that_knows_the_current_version_goes_through(self):
        name = self.scheduled()
        seen = self.svc.get_item("acme", "mgr@acme", name)
        moved = self.svc.reschedule("acme", "mgr@acme", name, self.w.later(7200), revision=seen["revision"], modified=seen["modified"])
        self.assertEqual(moved["status"], "Scheduled")

    def test_a_stale_revision_or_modified_time_is_refused_and_nothing_moves(self):
        name = self.scheduled()
        before = list(self.w.pubs.rows.values())[0]["scheduled_for"]
        seen = self.svc.get_item("acme", "mgr@acme", name)
        self.assertEqual(self.code(self.svc.reschedule, "acme", "mgr@acme", name, self.w.later(7200), revision=seen["revision"] + 1),
                         "content_stale")
        self.assertEqual(self.code(self.svc.reschedule, "acme", "mgr@acme", name, self.w.later(7200),
                                   modified="2020-01-01T00:00:00Z"), "content_stale")
        self.assertEqual(list(self.w.pubs.rows.values())[0]["scheduled_for"], before)

    def test_the_stale_message_is_plain(self):
        name = self.scheduled()
        with self.assertRaises(SalesAgentError) as ctx:
            self.svc.reschedule("acme", "mgr@acme", name, self.w.later(7200), revision=99)
        self.assertIn("Reload", str(ctx.exception.user_message if hasattr(ctx.exception, "user_message") else ctx.exception))

    def test_a_post_that_is_not_movable_is_refused(self):
        published = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        self.svc.publish_now("acme", "mgr@acme", published)
        self.assertEqual(self.code(self.svc.reschedule, "acme", "mgr@acme", published, self.w.later(7200)), "content_in_flight")
        self.w.run_all()
        self.assertEqual(self.code(self.svc.reschedule, "acme", "mgr@acme", published, self.w.later(7200)), "content_final")
        cancelled = self.svc.create_item("acme", "usr@acme", "x", variants=[self.w.fb_post()])["name"]
        self.svc.cancel_item("acme", "usr@acme", cancelled)
        self.assertEqual(self.code(self.svc.reschedule, "acme", "mgr@acme", cancelled, self.w.later(7200)), "content_final")

    def test_a_scheduled_post_that_lost_its_account_cannot_be_moved(self):
        name = self.scheduled()
        before = list(self.w.pubs.rows.values())[0]["scheduled_for"]
        variant = self.w.repo_c.variants_of(name)[0]
        self.w.repo_c.update("variant", variant["name"], account="")
        # Changing the account also changes what was approved, so the approval check refuses it first; the account check is the
        # second line of defence for any path that keeps the approval.
        self.assertIn(self.code(self.svc.reschedule, "acme", "mgr@acme", name, self.w.later(7200)),
                      ("content_stale_approval", "content_account_invalid"))
        self.assertEqual(list(self.w.pubs.rows.values())[0]["scheduled_for"], before)

    def test_another_company_cannot_move_it(self):
        name = self.scheduled()
        self.assertEqual(self.code(self.svc.reschedule, "beta", "mgr@beta", name, self.w.later(7200)), "content_not_found")


class LibraryPermissionTests(Base):
    def setUp(self):
        super().setUp()
        self.t = templates.save_template(self.d, "acme", "usr@acme", "Greeting", "caption", "Hello", channels=["facebook"], tags="a")
        self.h = templates.save_hashtag_set(self.d, "acme", "usr@acme", "Eid", "eid sale")

    def test_a_writer_can_copy_but_not_delete(self):
        copy = templates.copy_entry(self.d, "acme", "usr@acme", "template", self.t["id"])
        self.assertEqual((copy["title"], copy["text"], copy["channels"]), ("Copy of Greeting", "Hello", ["facebook"]))
        self.assertNotEqual(copy["id"], self.t["id"])
        again = templates.copy_entry(self.d, "acme", "usr@acme", "hashtag_set", self.h["id"])
        self.assertEqual((again["title"], again["tags"]), ("Copy of Eid", ["#eid", "#sale"]))
        self.assertEqual(self.code(templates.delete_entry, self.d, "acme", "usr@acme", "template", self.t["id"]), "content_permission")
        self.assertEqual(library.library(self.d, "acme", "usr@acme")["total"], 4)

    def test_a_manager_can_delete_and_it_is_audited(self):
        self.assertEqual(templates.delete_entry(self.d, "acme", "mgr@acme", "template", self.t["id"]), {"ok": True})
        self.assertEqual(library.library(self.d, "acme", "usr@acme", "template")["total"] + library.library(self.d, "acme", "usr@acme", "caption")["total"], 0)
        self.assertTrue(any(a[2] == "library_deleted" for a in self.d.audit.rows))

    def test_other_companies_cannot_copy_or_delete(self):
        for fn in (templates.copy_entry, templates.delete_entry):
            self.assertEqual(self.code(fn, self.d, "beta", "mgr@beta", "template", self.t["id"]), "content_not_found")
            self.assertEqual(self.code(fn, self.d, "beta", "mgr@beta", "hashtag_set", self.h["id"]), "content_not_found")
        self.assertEqual(library.library(self.d, "beta", "mgr@beta")["total"], 0)

    def test_copy_refuses_other_kinds_and_odd_ids(self):
        self.assertEqual(self.code(templates.copy_entry, self.d, "acme", "usr@acme", "media", "x"), "content_template_invalid")
        self.assertEqual(self.code(templates.copy_entry, self.d, "acme", "usr@acme", "template", "../x"), "content_not_found")

    def test_nobody_outside_the_company_can_copy(self):
        self.assertEqual(self.code(templates.copy_entry, self.d, "acme", "usr@beta", "template", self.t["id"]), "content_permission")


class IdeaMoveTests(Base):
    def test_ideas_move_between_new_saved_and_dismissed_and_used_is_final(self):
        idea = plan.create_idea(self.d, "acme", "usr@acme", "Eid")["name"]
        for status in ("Saved", "Dismissed", "New", "Saved"):
            self.assertEqual(plan.set_idea_status(self.d, "acme", "usr@acme", idea, status)["status"], status)
        self.w.repo_c.update("idea", idea, status="Used")
        self.assertEqual(self.code(plan.set_idea_status, self.d, "acme", "usr@acme", idea, "Dismissed"), "content_not_editable")

    def test_ideas_are_company_scoped_and_need_a_role(self):
        idea = plan.create_idea(self.d, "acme", "usr@acme", "Eid")["name"]
        self.assertEqual(self.code(plan.set_idea_status, self.d, "beta", "usr@beta", idea, "Saved"), "content_not_found")
        self.assertEqual(self.code(plan.set_idea_status, self.d, "acme", "stranger", idea, "Saved"), "content_permission")
        self.assertEqual(plan.list_ideas(self.d, "beta", "usr@beta")["total"], 0)


class PictureFailureTests(Base):
    def setUp(self):
        super().setUp()
        self.name = self.svc.create_item("acme", "usr@acme", "Eid", variants=[self.w.fb_post()])["name"]

    def ask(self):
        return self.svc.request_media("acme", "usr@acme", self.name, "image", confirm=True)["job_id"]

    def test_budget_hit_when_starting_is_plain_and_records_nothing(self):
        def boom(*a):
            raise BudgetExceeded("raw provider text https://x.example?key=1", "detail")
        self.d.media_requests.create = boom
        with self.assertRaises(SalesAgentError) as ctx:
            self.svc.request_media("acme", "usr@acme", self.name, "image", confirm=True)
        self.assertEqual(ctx.exception.code, "content_budget")
        self.assertNotIn("http", str(ctx.exception))
        self.assertEqual(self.svc.get_item("acme", "usr@acme", self.name)["media_requests"], [])

    def test_provider_failure_when_starting_is_plain(self):
        def boom(*a):
            raise ProviderRejected("The prompt was refused", "detail")
        self.d.media_requests.create = boom
        self.assertEqual(self.code(self.svc.request_media, "acme", "usr@acme", self.name, "image", True), "content_media_failed")

    def test_failures_are_classified_with_a_plain_next_step(self):
        job = self.ask()
        for outcome, reason in (({"status": "failed", "error": "Monthly budget reached"}, "budget"),
                                ({"status": "failed", "quality_status": "failed", "error": ""}, "quality"),
                                ({"status": "failed", "error": "The model was busy."}, "provider"),
                                ({"status": "failed"}, "unknown")):
            self.d.media_requests.outcome = outcome
            out = self.svc.get_media_request("acme", "usr@acme", self.name, job)
            self.assertEqual((out["state"], out["reason"], out["can_retry"]), ("failed", reason, True), outcome)
            self.assertTrue(out["error"] and "http" not in out["error"])

    def test_retry_only_after_a_failure_and_needs_the_cost_confirmed_again(self):
        job = self.ask()
        self.assertEqual(self.code(self.svc.retry_media_request, "acme", "usr@acme", self.name, job, True), "content_not_editable")
        self.d.media_requests.outcome = {"status": "failed", "error": "The model was busy."}
        first = self.svc.retry_media_request("acme", "usr@acme", self.name, job, False)
        self.assertTrue(first["needs_confirm"])
        self.assertEqual(len(self.d.media_requests.jobs), 1)
        again = self.svc.retry_media_request("acme", "usr@acme", self.name, job, True)
        self.assertEqual(again["job_id"], "JOB-2")
        view = self.svc.get_item("acme", "usr@acme", self.name)
        self.assertEqual([m["job_id"] for m in view["pending_media_requests"]], ["JOB-2"])      # the failed one is closed
        self.assertEqual(view["media_requests"][0]["retried_as"], "JOB-2")

    def test_retry_of_another_posts_or_companys_request_is_refused(self):
        job = self.ask()
        self.d.media_requests.outcome = {"status": "failed"}
        other = self.svc.create_item("acme", "usr@acme", "Other", variants=[self.w.fb_post()])["name"]
        self.assertEqual(self.code(self.svc.retry_media_request, "acme", "usr@acme", other, job, True), "content_not_found")
        self.assertEqual(self.code(self.svc.retry_media_request, "beta", "usr@beta", self.name, job, True), "content_not_found")
        self.assertEqual(len(self.d.media_requests.jobs), 1)

    def test_a_carousel_is_ready_only_when_every_slide_has_a_picture(self):
        done = {"status": "needs_review"}
        slides = [{"asset": "A1", "revision": 1, "status": "needs_review"}, {"asset": "A2", "revision": 3, "status": "needs_review"}]
        out = mp.view("J", "carousel", done, slides, {"A1": "approved"})
        self.assertEqual([(p["slide"], p["asset"], p["approved"]) for p in out["pictures"]], [(1, "A1", True), (2, "A2", False)])
        self.assertEqual((out["slides_total"], out["slides_ready"], out["state"]), (2, 2, "ready"))
        partial = mp.view("J", "carousel", done, [slides[0], {"status": "generating"}])
        self.assertEqual((partial["state"], partial["pictures"], partial["slides_ready"]), ("working", [], 1))
        broken = mp.view("J", "carousel", done, [slides[0], {"status": "failed", "error": "Monthly budget reached"}])
        self.assertEqual((broken["state"], broken["reason"], broken["can_retry"], broken["pictures"]), ("failed", "budget", True, []))

    def test_a_pending_request_comes_back_with_the_item_after_a_reload_until_it_is_closed(self):
        job = self.ask()
        view = self.svc.get_item("acme", "usr@acme", self.name)
        self.assertEqual([(m["job_id"], m["kind"]) for m in view["pending_media_requests"]], [(job, "image")])
        self.assertEqual(self.svc.get_media_request("acme", "usr@acme", self.name, job)["state"], "working")
        self.assertEqual(self.svc.close_media_request("acme", "usr@acme", self.name, job), {"ok": True})
        self.assertEqual(self.svc.get_item("acme", "usr@acme", self.name)["pending_media_requests"], [])

    def test_old_requests_do_not_come_back_and_only_the_latest_five_do(self):
        for _ in range(7):
            self.ask()
        self.assertEqual(len(self.svc.get_item("acme", "usr@acme", self.name)["pending_media_requests"]), 5)
        self.w.advance(3 * 86400)
        self.assertEqual(self.svc.get_item("acme", "usr@acme", self.name)["pending_media_requests"], [])

    def test_closing_needs_a_request_from_this_post_in_this_company(self):
        job = self.ask()
        self.assertEqual(self.code(self.svc.close_media_request, "acme", "usr@acme", self.name, "JOB-99"), "content_not_found")
        self.assertEqual(self.code(self.svc.close_media_request, "beta", "usr@beta", self.name, job), "content_not_found")


if __name__ == "__main__":
    unittest.main()
