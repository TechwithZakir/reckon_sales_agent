"""Scheduling and publishing through the existing publishing service, the social post path and by-hand tasks (no bench)."""
import unittest

from content_world import ContentWorld

from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    SalesAgentError,
)


class Base(unittest.TestCase):
    def setUp(self):
        self.w = ContentWorld()
        self.addCleanup(self.w.cleanup)
        self.svc = self.w.svc

    def code(self, fn, *a, **k):
        with self.assertRaises(SalesAgentError) as ctx:
            fn(*a, **k)
        return ctx.exception.code

    def pubs(self):
        return list(self.w.pubs.rows.values())


class MediaPostTests(Base):
    def test_scheduling_an_approved_picture_post_makes_one_scheduled_publication(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        when = self.w.later()
        view = self.svc.schedule_item("acme", "mgr@acme", name, when)
        self.assertEqual(view["status"], "Scheduled")
        variant = view["variants"][0]
        self.assertEqual((variant["status"], variant["publication_doctype"]), ("Scheduled", "Media Publication"))
        rows = self.pubs()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["status"], rows[0]["channel"], rows[0]["account"], rows[0]["company"]),
                         ("scheduled", "Facebook Page", "acme-fb", "acme"))
        self.assertEqual(rows[0]["caption"], "Eid sale starts today\n\n#eid")        # the composed text is what is sent

    def test_the_worker_publishes_at_the_time_and_the_item_follows(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        self.svc.schedule_item("acme", "mgr@acme", name, self.w.later())
        self.w.advance(3700)
        self.w.pub.publish_due()
        self.assertEqual(self.w.run_all(), ["published"])
        view = self.svc.get_item("acme", "usr@acme", name)
        self.assertEqual((view["status"], view["variants"][0]["status"]), ("Published", "Published"))
        self.assertTrue(view["variants"][0]["external_id"])
        self.assertEqual(view["actions"], ["duplicate"])

    def test_publish_now_queues_it_and_shows_publishing_then_published(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        view = self.svc.publish_now("acme", "mgr@acme", name)
        self.assertEqual(view["status"], "Publishing")
        self.w.run_all()
        self.assertEqual(self.svc.get_item("acme", "usr@acme", name)["status"], "Published")

    def test_a_post_changed_after_approval_is_refused_at_schedule_and_publish_time(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        variant = self.w.repo_c.variants_of(name)[0]
        self.w.repo_c.update("variant", variant["name"], caption="Sneaky change")          # bypasses the service
        for call in (lambda: self.svc.schedule_item("acme", "mgr@acme", name, self.w.later()),
                     lambda: self.svc.publish_now("acme", "mgr@acme", name)):
            self.assertEqual(self.code(call), "content_stale_approval")
        self.assertEqual(self.pubs(), [])

    def test_only_a_manager_may_schedule_or_publish(self):
        name = self.w.approved_item()
        self.assertEqual(self.code(self.svc.schedule_item, "acme", "usr@acme", name, self.w.later()), "content_permission")
        self.assertEqual(self.code(self.svc.publish_now, "acme", "usr@acme", name), "content_permission")
        self.assertEqual(self.code(self.svc.schedule_item, "beta", "mgr@beta", name, self.w.later()), "content_not_found")

    def test_the_approver_losing_the_right_to_approve_stops_the_post(self):
        name = self.w.approved_item()
        self.w.deps.checks.users["mgr@acme"] = ("acme", "writer")
        self.w.deps.checks.add("mgr2@acme", "acme", "manager")
        self.assertEqual(self.code(self.svc.schedule_item, "acme", "mgr2@acme", name, self.w.later()), "content_stale_approval")

    def test_times_must_be_in_the_future_and_within_ninety_days(self):
        name = self.w.approved_item()
        self.assertEqual(self.code(self.svc.schedule_item, "acme", "mgr@acme", name, self.w.now - 10), "content_time_past")
        self.assertEqual(self.code(self.svc.schedule_item, "acme", "mgr@acme", name, self.w.now + 10), "content_time_past")
        self.assertEqual(self.code(self.svc.schedule_item, "acme", "mgr@acme", name, self.w.now + 91 * 86400), "content_time_far")
        self.assertEqual(self.code(self.svc.schedule_item, "acme", "mgr@acme", name, "next tuesday"), "content_time_invalid")

    def test_a_time_without_an_offset_is_read_in_the_company_time_zone(self):
        from reckon_sales_agent.content_studio import calendar as cal

        self.assertEqual(cal.parse_time("2027-01-15T14:00:00", "Asia/Dhaka"), cal.parse_time("2027-01-15T08:00:00Z"))

    def test_a_picture_losing_approval_before_the_time_stops_the_publication(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        self.svc.schedule_item("acme", "mgr@acme", name, self.w.later())
        asset = self.w.repo_c.variants_of(name)[0]["media"][0]["asset"]
        self.w.repo.approvals.clear()
        self.w.advance(3700)
        self.w.pub.publish_due()
        self.assertEqual(self.w.run_all(), ["failed"])
        view = self.svc.get_item("acme", "usr@acme", name)
        self.assertEqual(view["status"], "Failed")
        self.assertIn("approval", view["variants"][0]["last_error"].lower())
        self.assertTrue(asset)

    def test_a_failed_post_can_be_sent_again_while_the_approval_is_current(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        self.w.chans.channel("acme", "Facebook Page").failures = [ProviderRejected("The page refused it.")]
        self.svc.publish_now("acme", "mgr@acme", name)
        self.w.run_all()
        view = self.svc.get_item("acme", "mgr@acme", name)
        self.assertEqual(view["status"], "Failed")
        self.assertIn("publish_now", view["actions"])
        again = self.svc.publish_now("acme", "mgr@acme", name)
        self.assertEqual(again["status"], "Publishing")
        self.w.run_all()
        self.assertEqual(self.svc.get_item("acme", "usr@acme", name)["status"], "Published")

    def test_the_same_post_in_two_items_is_not_sent_twice(self):
        picture = self.w.picture()
        variants = [{**self.w.fb_post(), "media": [picture]}]
        a = self.w.approved_item(variants=variants, title="A")
        b = self.w.approved_item(variants=variants, title="B")
        self.svc.schedule_item("acme", "mgr@acme", a, self.w.later())
        self.assertEqual(self.code(self.svc.schedule_item, "acme", "mgr@acme", b, self.w.later(7200)), "content_in_flight")
        self.assertEqual(len(self.pubs()), 1)


class RescheduleAndCancelTests(Base):
    def scheduled(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        self.svc.schedule_item("acme", "mgr@acme", name, self.w.later())
        return name

    def test_reschedule_moves_the_time_and_keeps_the_approval(self):
        name = self.scheduled()
        new = self.w.later(7200)
        view = self.svc.reschedule("acme", "mgr@acme", name, new)
        self.assertEqual((view["status"], view["approval_current"], view["revision"]), ("Scheduled", True, 1))
        self.assertEqual(self.pubs()[0]["scheduled_for"], new)
        self.assertEqual(view["variants"][0]["scheduled_for"], "2027-01-15T10:00:00Z")

    def test_reschedule_to_the_past_or_by_a_writer_is_refused_and_nothing_moves(self):
        name = self.scheduled()
        before = self.pubs()[0]["scheduled_for"]
        self.assertEqual(self.code(self.svc.reschedule, "acme", "mgr@acme", name, self.w.now - 5), "content_time_past")
        self.assertEqual(self.code(self.svc.reschedule, "acme", "usr@acme", name, self.w.later(7200)), "content_permission")
        self.assertEqual(self.pubs()[0]["scheduled_for"], before)

    def test_reschedule_after_tampering_is_refused(self):
        name = self.scheduled()
        self.w.repo_c.update("variant", self.w.repo_c.variants_of(name)[0]["name"], caption="Changed behind our back")
        self.assertEqual(self.code(self.svc.reschedule, "acme", "mgr@acme", name, self.w.later(7200)), "content_stale_approval")

    def test_a_writer_can_move_the_plan_time_of_a_draft(self):
        name = self.svc.create_item("acme", "usr@acme", "x", variants=[self.w.fb_post()])["name"]
        view = self.svc.reschedule("acme", "usr@acme", name, self.w.later(86400))
        self.assertEqual(view["planned_at"], "2027-01-16T08:00:00Z")

    def test_editing_a_scheduled_post_cancels_the_publication_and_clears_approval(self):
        name = self.scheduled()
        view = self.svc.update_item("acme", "usr@acme", name, variants=[self.w.fb_post(media=True, caption="New text")])
        self.assertEqual((view["status"], view["revision"]), ("Draft", 2))
        self.assertEqual([p["status"] for p in self.pubs()], ["cancelled"])
        self.assertEqual(view["variants"][0]["publication"], "")
        self.w.advance(7200)
        self.w.pub.publish_due()
        self.assertEqual(self.w.run_all(), [])
        self.assertIsNotNone(view["planned_at"])                    # the planned time is kept for the new draft

    def test_cancel_stops_the_publication(self):
        name = self.scheduled()
        self.assertEqual(self.code(self.svc.cancel_item, "acme", "usr@acme", name), "content_permission")
        view = self.svc.cancel_item("acme", "mgr@acme", name)
        self.assertEqual((view["status"], view["variants"][0]["status"]), ("Cancelled", "Cancelled"))
        self.assertEqual([p["status"] for p in self.pubs()], ["cancelled"])
        self.assertEqual(self.code(self.svc.cancel_item, "acme", "mgr@acme", name), "content_final")
        self.assertEqual(self.code(self.svc.update_item, "acme", "usr@acme", name, title="x"), "content_final")

    def test_a_writer_can_cancel_their_own_draft_only(self):
        mine = self.svc.create_item("acme", "usr@acme", "mine")["name"]
        other = self.svc.create_item("acme", "mgr@acme", "theirs")["name"]
        self.assertEqual(self.svc.cancel_item("acme", "usr@acme", mine)["status"], "Cancelled")
        self.assertEqual(self.code(self.svc.cancel_item, "acme", "usr@acme", other), "content_permission")

    def test_nothing_changes_while_a_post_is_being_sent(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)])
        self.svc.publish_now("acme", "mgr@acme", name)
        pub = self.pubs()[0]["name"]
        self.w.pubs.claim(pub, ("approved",), self.w.now)                 # a worker took it
        for fn in (lambda: self.svc.cancel_item("acme", "mgr@acme", name),
                   lambda: self.svc.update_item("acme", "usr@acme", name, title="x"),
                   lambda: self.svc.reschedule("acme", "mgr@acme", name, self.w.later())):
            self.assertEqual(self.code(fn), "content_in_flight")


class OtherRoutesTests(Base):
    def test_a_text_only_facebook_post_goes_through_the_social_post_path(self):
        name = self.w.approved_item(variants=[self.w.fb_post()])
        view = self.svc.schedule_item("acme", "mgr@acme", name, self.w.later())
        variant = view["variants"][0]
        self.assertEqual((variant["status"], variant["publication_doctype"]), ("Scheduled", "Sales Social Post"))
        self.assertEqual(self.pubs(), [])
        post = self.w.deps.text_posts.posts[variant["publication"]]
        self.assertEqual((post["company"], post["text"]), ("acme", "Eid sale starts today\n\n#eid"))
        self.w.deps.text_posts.posts[variant["publication"]]["status"] = "published"
        self.w.deps.text_posts.posts[variant["publication"]]["external_url"] = "https://example.invalid/p/1"
        self.assertEqual(self.svc.get_item("acme", "usr@acme", name)["status"], "Published")

    def test_a_text_post_is_cancelled_with_its_item(self):
        name = self.w.approved_item(variants=[self.w.fb_post()])
        ref = self.svc.schedule_item("acme", "mgr@acme", name, self.w.later())["variants"][0]["publication"]
        self.svc.cancel_item("acme", "mgr@acme", name)
        self.assertEqual(self.w.deps.text_posts.posts[ref]["status"], "cancelled")

    def test_instagram_and_other_channels_become_a_post_by_hand_task(self):
        variants = [{"channel": "instagram", "account": "acme-ig", "caption": "Hello", "media": [self.w.picture()]},
                    {"channel": "x", "caption": "Short and sweet", "link": "https://example.com"},
                    {"channel": "blog", "title": "News", "summary": "Sum", "caption": "Body text"}]
        name = self.w.approved_item(variants=variants)
        view = self.svc.schedule_item("acme", "mgr@acme", name, self.w.later())
        self.assertEqual(view["status"], "Scheduled")
        self.assertTrue(all(v["manual"] and v["publication_doctype"] == "ToDo" for v in view["variants"]))
        self.assertEqual(self.pubs(), [])
        tasks = self.w.deps.tasks.tasks
        self.assertEqual(len(tasks), 3)
        x_task = next(t for t in tasks.values() if t["channel"] == "X")
        self.assertIn("Short and sweet", x_task["text"])
        self.assertIn("https://example.com", x_task["text"])
        self.assertIn("mark_posted", view["actions"])

    def test_marking_by_hand_posts_finishes_the_item(self):
        name = self.w.approved_item(variants=[{"channel": "x", "caption": "Hi"}, {"channel": "blog", "title": "T", "caption": "B"}])
        self.svc.publish_now("acme", "mgr@acme", name)
        self.assertEqual(self.code(self.svc.mark_posted, "acme", "usr@acme", name, "x"), "content_permission")
        self.assertEqual(self.code(self.svc.mark_posted, "acme", "mgr@acme", name, "x", "ftp://x"), "content_template_invalid")
        half = self.svc.mark_posted("acme", "mgr@acme", name, "x", "https://x.com/acme/status/1")
        self.assertEqual(half["status"], "Scheduled")
        done = self.svc.mark_posted("acme", "mgr@acme", name, "blog")
        self.assertEqual(done["status"], "Published")
        self.assertFalse(any(t["open"] for t in self.w.deps.tasks.tasks.values()))
        self.assertEqual(self.code(self.svc.mark_posted, "acme", "mgr@acme", name, "facebook"), "content_manual_only")

    def test_a_carousel_or_video_on_facebook_is_posted_by_hand_not_through_the_picture_service(self):
        from reckon_sales_agent.content_studio import channel_rules as cr

        self.assertEqual(cr.publish_route("facebook", ["image"]), "media_publication")
        self.assertEqual(cr.publish_route("facebook", ["video"]), "manual")
        self.assertEqual(cr.publish_route("facebook", ["image", "image"]), "manual")
        self.assertEqual(cr.publish_route("facebook", []), "text_post")
        self.assertEqual(cr.publish_route("instagram", ["image"]), "manual")

    def test_one_bad_channel_creates_nothing(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True),
                                              {"channel": "linkedin", "account": "acme-li", "caption": "Hi"}])
        self.w.deps.accounts.rows = [r for r in self.w.deps.accounts.rows if r["account"] != "acme-li"]
        self.assertEqual(self.code(self.svc.schedule_item, "acme", "mgr@acme", name, self.w.later()), "content_account_invalid")
        self.assertEqual(self.pubs(), [])
        self.assertEqual(self.w.deps.text_posts.posts, {})
        self.assertEqual(self.svc.get_item("acme", "mgr@acme", name)["status"], "Approved")

    def test_a_failure_halfway_cancels_what_was_already_made(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True), {"channel": "x", "caption": "Hi"},
                                              {"channel": "linkedin", "account": "acme-li", "caption": "Hello",
                                               "media": [self.w.picture()]}])
        original = self.w.pub.schedule
        calls = []

        def flaky(company, user, publication, when):
            calls.append(publication)
            if len(calls) == 2:
                raise ProviderUnavailable("boom", "detail")
            return original(company, user, publication, when)

        self.w.pub.schedule = flaky
        with self.assertRaises(SalesAgentError):
            self.svc.schedule_item("acme", "mgr@acme", name, self.w.later())
        self.assertTrue(all(p["status"] in ("cancelled", "draft") for p in self.pubs()))
        self.assertFalse(any(t["open"] for t in self.w.deps.tasks.tasks.values()))
        view = self.svc.get_item("acme", "mgr@acme", name)
        self.assertEqual(view["status"], "Approved")
        self.assertTrue(all(v["publication"] == "" for v in view["variants"]))

    def test_a_partly_published_item_shows_it_and_can_retry_the_failed_channel(self):
        name = self.w.approved_item(variants=[self.w.fb_post(media=True), {"channel": "linkedin", "account": "acme-li",
                                                                           "caption": "Hello", "media": [self.w.picture()]}])
        self.w.chans.channel("acme", "LinkedIn").failures = [ProviderRejected("LinkedIn refused it.")]
        self.svc.publish_now("acme", "mgr@acme", name)
        self.w.run_all()
        view = self.svc.get_item("acme", "mgr@acme", name)
        self.assertEqual(view["status"], "Partly Published")
        self.svc.publish_now("acme", "mgr@acme", name)
        self.w.run_all()
        self.assertEqual(self.svc.get_item("acme", "mgr@acme", name)["status"], "Published")

    def test_sync_all_mirrors_results_for_every_company(self):
        a = self.w.approved_item("acme", variants=[self.w.fb_post(media=True)])
        b = self.w.approved_item("beta", variants=[self.w.fb_post("beta", media=True)])
        self.svc.publish_now("acme", "mgr@acme", a)
        self.svc.publish_now("beta", "mgr@beta", b)
        self.w.run_all()
        self.assertEqual(self.svc.sync_all(), 2)
        self.assertEqual([self.w.repo_c.get("item", n)["status"] for n in (a, b)], ["Published", "Published"])


if __name__ == "__main__":
    unittest.main()
