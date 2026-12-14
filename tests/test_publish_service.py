import unittest

from publish_world import new_publish_world

from reckon_sales_agent.contracts.errors import (
    ApprovalRequired,
    PermissionDenied,
    ProviderRejected,
    ProviderUnavailable,
    ValidationFailed,
)
from reckon_sales_agent.media.publishing import states as st
from reckon_sales_agent.media.publishing.service import snapshot_from_rows

MGR, USER, FAKE = "mgr@acme", "usr@acme", st.FAKE_CHANNEL


class Base(unittest.TestCase):
    def setUp(self):
        self.w = new_publish_world(self)
        self.svc = self.w.pub
        self.asset, self.rev = self.w.seed_approved("acme")

    def draft(self, caption="Hello customers", channel="LinkedIn", account="acme-li", user=USER):
        return self.svc.create("acme", user, self.asset, self.rev, channel, account, caption)

    def li(self):
        return self.w.chans.channel("acme", "LinkedIn")

    def go(self, name=None):
        view = self.draft() if name is None else {"name": name}
        self.svc.publish_now("acme", MGR, view["name"])
        return view["name"], self.w.run_all()


class CreateAndApproval(Base):
    def test_create_makes_a_draft_and_sends_nothing(self):
        v = self.draft()
        self.assertEqual((v["status"], v["requested_by"], v["revision"]), ("draft", USER, 1))
        self.assertEqual(self.li().posts, [])
        self.assertEqual(self.w.enqueued, [])

    def test_only_managers_publish_schedule_cancel_or_retry(self):
        name = self.draft()["name"]
        for call in (lambda: self.svc.publish_now("acme", USER, name),
                     lambda: self.svc.schedule("acme", USER, name, self.w.now + 3600),
                     lambda: self.svc.cancel("acme", USER, name),
                     lambda: self.svc.retry("acme", USER, name)):
            with self.assertRaises(PermissionDenied):
                call()
        self.assertEqual(self.w.enqueued, [])

    def test_unapproved_revision_cannot_be_published(self):
        asset, rev = self.w.seed_revision("acme", approved=False)
        name = self.svc.create("acme", USER, asset, rev, "LinkedIn", "acme-li", "x")["name"]
        with self.assertRaises(ApprovalRequired):
            self.svc.publish_now("acme", MGR, name)
        with self.assertRaises(ApprovalRequired):
            self.svc.schedule("acme", MGR, name, self.w.now + 3600)
        self.assertEqual(self.w.enqueued, [])
        self.assertEqual(self.w.pubs.rows[name]["status"], "draft")

    def test_status_alone_is_not_enough_an_approve_decision_must_be_on_record(self):
        asset, rev = self.w.seed_revision("acme", approved=True)          # status approved but no Media Approval row
        name = self.svc.create("acme", USER, asset, rev, "LinkedIn", "acme-li", "x")["name"]
        with self.assertRaises(ApprovalRequired):
            self.svc.publish_now("acme", MGR, name)

    def test_approval_records_who_what_revision_and_when(self):
        name = self.draft()["name"]
        self.w.now += 5
        self.svc.publish_now("acme", MGR, name)
        row = self.w.pubs.rows[name]
        self.assertEqual((row["approved_by"], row["revision"], row["approved_on"], row["revision_approved_by"]),
                         (MGR, 1, self.w.now, MGR))
        self.assertTrue(row["approval_fingerprint"])

    def test_instagram_and_unknown_channels_are_refused_in_plain_words(self):
        with self.assertRaises(ValidationFailed) as ctx:
            self.draft(channel="Instagram", account="x")
        self.assertEqual(ctx.exception.code, "publish_manual")
        with self.assertRaises(ValidationFailed):
            self.draft(channel="TikTok")

    def test_account_must_belong_to_the_company(self):
        with self.assertRaises(ValidationFailed):
            self.draft(account="beta-li")

    def test_fake_channel_needs_the_switch(self):
        self.svc.allow_fake = False
        with self.assertRaises(ValidationFailed):
            self.draft(channel=FAKE, account="")

    def test_caption_required_and_capped(self):
        with self.assertRaises(ValidationFailed):
            self.draft(caption="   ")
        with self.assertRaises(ValidationFailed):
            self.draft(caption="x" * 5001)


class Publishing(Base):
    def test_published_with_bytes_from_drive_and_no_temp_file_left(self):
        name, out = self.go()
        row = self.w.pubs.rows[name]
        self.assertEqual((out, row["status"]), (["published"], "published"))
        self.assertTrue(row["external_id"].startswith("fake-"))
        post = self.li().posts[0]
        self.assertGreater(len(post.media), 50)
        self.assertEqual(self.w.workspaces.list_job_ids(), [])
        self.assertEqual(row["attempts"], 1)

    def test_a_duplicate_worker_run_posts_once(self):
        name, _ = self.go()
        self.assertEqual(self.svc.run_publication(name), "skipped")
        self.assertEqual(len(self.li().posts), 1)

    def test_claim_race_only_one_worker_posts(self):
        name = self.draft()["name"]
        self.svc.publish_now("acme", MGR, name)
        self.assertTrue(self.w.pubs.claim(name, ("approved",), self.w.now))      # another worker got there first
        self.assertEqual(self.svc.run_publication(name), "skipped")
        self.assertEqual(self.li().posts, [])

    def test_a_published_post_cannot_be_cancelled_or_republished(self):
        name, _ = self.go()
        for call in (lambda: self.svc.cancel("acme", MGR, name), lambda: self.svc.publish_now("acme", MGR, name)):
            with self.assertRaises(ValidationFailed):
                call()

    def test_schedule_waits_for_its_time(self):
        name = self.draft()["name"]
        when = self.w.now + 3600
        v = self.svc.schedule("acme", MGR, name, when)
        self.assertEqual(v["status"], "scheduled")
        self.assertEqual(self.svc.publish_due(), {"queued": 0, "unknown": 0})
        self.w.now = when + 1
        self.assertEqual(self.svc.publish_due()["queued"], 1)
        self.assertEqual(self.w.run_all(), ["published"])

    def test_schedule_time_must_be_in_range(self):
        name = self.draft()["name"]
        for bad in (self.w.now - 10, self.w.now + 10, self.w.now + 200 * 86400, "soon"):
            with self.assertRaises(ValidationFailed):
                self.svc.schedule("acme", MGR, name, bad)

    def test_duplicate_schedule_is_idempotent(self):
        a = self.draft()
        b = self.draft()
        self.assertEqual(a["name"], b["name"])
        self.svc.schedule("acme", MGR, a["name"], self.w.now + 3600)
        c = self.draft()
        self.assertEqual(c["name"], a["name"])
        self.assertEqual(len(self.w.pubs.rows), 1)
        self.svc.cancel("acme", MGR, a["name"])
        d = self.draft()                                                   # a cancelled post may be planned again
        self.assertNotEqual(d["name"], a["name"])

    def test_different_text_or_account_is_a_different_post(self):
        a = self.draft("one")
        b = self.draft("two")
        c = self.draft("one", channel="Facebook Page", account="acme-fb")
        self.assertEqual(len({a["name"], b["name"], c["name"]}), 3)

    def test_the_channel_that_does_not_need_bytes_never_gets_a_download(self):
        self.li().needs_bytes = False
        name, out = self.go()
        self.assertEqual(out, ["published"])
        self.assertIsNone(self.li().posts[0].media)


class Rechecks(Base):
    def scheduled(self):
        name = self.draft()["name"]
        self.svc.schedule("acme", MGR, name, self.w.now + 3600)
        self.w.now += 3601
        return name

    def fire(self, name):
        self.assertEqual(self.svc.publish_due()["queued"], 1)
        return self.w.run_all()

    def test_revoked_approval_blocks_the_scheduled_post(self):
        name = self.scheduled()
        self.w.repo.revs[(self.asset, self.rev)]["approval_status"] = "rejected"
        self.assertEqual(self.fire(name), ["failed"])
        row = self.w.pubs.rows[name]
        self.assertEqual(row["status"], "failed")
        self.assertIn("approval", row["error"])
        self.assertEqual(self.li().posts, [])

    def test_approval_record_removed_also_blocks(self):
        name = self.scheduled()
        del self.w.repo.approvals[(self.asset, self.rev)]
        self.assertEqual(self.fire(name), ["failed"])
        self.assertEqual(self.li().posts, [])

    def test_kill_switch_holds_the_post_without_losing_it(self):
        name = self.scheduled()
        self.w.policy.kill.add("acme")
        self.assertEqual(self.fire(name), ["held"])
        self.assertEqual((self.w.pubs.rows[name]["status"], self.li().posts), ("scheduled", []))
        self.w.policy.kill.clear()
        self.assertEqual(self.fire(name), ["published"])

    def test_kill_switch_of_another_company_does_not_matter(self):
        self.w.policy.kill.add("beta")
        self.assertEqual(self.go()[1], ["published"])

    def test_vendor_switch_off_holds(self):
        name = self.scheduled()
        self.w.policy.enabled = False
        self.assertEqual(self.fire(name), ["held"])

    def test_a_post_that_is_far_too_late_is_not_sent_silently(self):
        name = self.scheduled()
        self.w.policy.kill.add("acme")
        self.w.now += 25 * 3600
        self.assertEqual(self.fire(name), ["failed"])
        self.assertIn("missed", self.w.pubs.rows[name]["error"])

    def test_edit_after_approval_is_refused(self):
        name = self.scheduled()
        self.w.pubs.rows[name]["caption"] = "Something else entirely"
        self.assertEqual(self.fire(name), ["failed"])
        self.assertIn("changed", self.w.pubs.rows[name]["error"])
        self.assertEqual(self.li().posts, [])

    def test_approver_who_lost_permission_stops_the_post(self):
        name = self.scheduled()
        self.w.checks.users.pop(MGR)
        self.assertEqual(self.fire(name), ["failed"])
        self.assertEqual(self.li().posts, [])

    def test_inactive_subscription_stops_the_post(self):
        name = self.scheduled()
        self.w.checks.entitled_companies.discard("acme")
        self.assertEqual(self.fire(name), ["failed"])

    def test_disconnected_account_stops_the_post(self):
        name = self.scheduled()
        self.w.chans.accounts.discard(("acme", "LinkedIn", "acme-li"))
        self.assertEqual(self.fire(name), ["failed"])
        self.assertEqual(self.li().posts, [])

    def test_daily_limit_holds_scheduled_and_fails_send_now(self):
        self.w.policy.limit = 1
        t0 = self.w.now
        self.assertEqual(self.go()[1], ["published"])
        other = self.svc.create("acme", USER, self.asset, self.rev, "LinkedIn", "acme-li", "second")["name"]
        self.svc.publish_now("acme", MGR, other)
        self.assertEqual(self.w.run_all(), ["failed"])
        self.assertIn("daily limit", self.w.pubs.rows[other]["error"])
        third = self.svc.create("acme", USER, self.asset, self.rev, "LinkedIn", "acme-li", "third")["name"]
        self.svc.schedule("acme", MGR, third, self.w.now + 3600)
        self.w.now += 3601
        self.assertEqual(self.fire(third), ["held"])
        self.w.now = t0 + 86401                                              # the first post left the 24 hour window
        self.assertEqual(self.fire(third), ["published"])

    def test_limit_is_per_company(self):
        self.w.policy.limit = 1
        self.go()
        asset, rev = self.w.seed_approved("beta")
        name = self.svc.create("beta", "usr@beta", asset, rev, "LinkedIn", "beta-li", "hi")["name"]
        self.svc.publish_now("beta", "mgr@beta", name)
        self.assertEqual(self.w.run_all(), ["published"])


class Failures(Base):
    def test_retryable_error_is_retried_later_then_published(self):
        self.li().failures = [ProviderUnavailable("The channel could not be reached.", "x")]
        name, out = self.go()
        row = self.w.pubs.rows[name]
        self.assertEqual((out, row["status"], row["attempts"]), (["retry"], "scheduled", 1))
        self.assertGreater(row["scheduled_for"], self.w.now)
        self.assertIn("try again", row["error"])
        self.w.now = row["scheduled_for"] + 1
        self.svc.publish_due()
        self.assertEqual(self.w.run_all(), ["published"])
        self.assertEqual(self.w.pubs.rows[name]["attempts"], 2)

    def test_gives_up_after_the_attempt_limit(self):
        self.li().failures = [ProviderUnavailable("down", "x") for _ in range(5)]
        name, _ = self.go()
        for _i in range(st.MAX_ATTEMPTS):
            self.w.now = (self.w.pubs.rows[name]["scheduled_for"] or self.w.now) + 1
            self.svc.publish_due()
            self.w.run_all()
        row = self.w.pubs.rows[name]
        self.assertEqual((row["status"], row["attempts"]), ("failed", st.MAX_ATTEMPTS))

    def test_rejection_is_not_retried_and_manager_can_retry_by_hand(self):
        self.li().failures = [ProviderRejected("The channel did not accept the post.", "x")]
        name, out = self.go()
        self.assertEqual((out, self.w.pubs.rows[name]["status"]), (["failed"], "failed"))
        self.assertEqual(self.w.pubs.rows[name]["error"], "The channel did not accept the post.")
        self.svc.retry("acme", MGR, name)
        self.assertEqual(self.w.run_all(), ["published"])

    def test_unexpected_error_gives_a_generic_message_and_logs(self):
        self.li().failures = [RuntimeError("token=SECRET123 https://x/?sig=abc")]
        name, _ = self.go()
        row = self.w.pubs.rows[name]
        self.assertEqual(row["status"], "failed")
        self.assertNotIn("SECRET123", row["error"])
        self.assertNotIn("https", row["error"])
        self.assertEqual(self.w.logged, [("Sales Agent publishing failed", "RuntimeError")])

    def test_revoked_drive_access_during_publish_fails_plainly_without_posting(self):
        self.w.conn.rows["acme"].status = "Revoked"
        name, out = self.go()
        row = self.w.pubs.rows[name]
        self.assertEqual((out, row["status"]), (["failed"], "failed"))
        self.assertTrue(row["error"])
        self.assertNotIn("access-acme", row["error"])
        self.assertEqual(self.li().posts, [])
        self.assertEqual(self.w.workspaces.list_job_ids(), [])

    def test_another_companys_drive_file_is_never_read(self):
        other_asset, other_rev = self.w.seed_approved("beta")
        foreign = self.w.repo.revs[(other_asset, other_rev)]["drive_file_id"]
        self.w.repo.revs[(self.asset, self.rev)]["drive_file_id"] = foreign      # a corrupted pointer
        name, out = self.go()
        self.assertEqual(out, ["failed"])
        self.assertEqual(self.li().posts, [])

    def test_dead_worker_leaves_unknown_outcome_and_needs_confirmation(self):
        name = self.draft()["name"]
        self.svc.publish_now("acme", MGR, name)
        self.w.pubs.claim(name, ("approved",), self.w.now)                       # worker took it, then died
        self.w.now += st.STALE_PUBLISHING_SECONDS + 1
        self.assertEqual(self.svc.publish_due()["unknown"], 1)
        row = self.w.pubs.rows[name]
        self.assertEqual((row["status"], row["outcome_unknown"]), ("failed", 1))
        with self.assertRaises(ValidationFailed) as ctx:
            self.svc.retry("acme", MGR, name)
        self.assertEqual(ctx.exception.code, "publish_confirm_needed")
        self.svc.retry("acme", MGR, name, confirm_not_posted=True)
        self.assertIn("published", self.w.run_all())
        self.assertEqual(len(self.li().posts), 1)

    def test_cannot_cancel_while_sending(self):
        name = self.draft()["name"]
        self.svc.publish_now("acme", MGR, name)
        self.w.pubs.claim(name, ("approved",), self.w.now)
        with self.assertRaises(ValidationFailed):
            self.svc.cancel("acme", MGR, name)


class CompanyScope(Base):
    def test_foreign_company_cannot_see_change_or_cancel(self):
        name = self.draft()["name"]
        for call in (lambda: self.svc.get("beta", "usr@beta", name),
                     lambda: self.svc.cancel("beta", "mgr@beta", name),
                     lambda: self.svc.publish_now("beta", "mgr@beta", name),
                     lambda: self.svc.submit("beta", "usr@beta", name)):
            with self.assertRaises(PermissionDenied):
                call()
        self.assertEqual(self.svc.list("beta", "usr@beta"), [])
        self.assertEqual(self.w.pubs.rows[name]["status"], "draft")

    def test_cannot_post_another_companys_picture(self):
        other, rev = self.w.seed_approved("beta")
        with self.assertRaises(PermissionDenied):
            self.svc.create("acme", USER, other, rev, "LinkedIn", "acme-li", "x")

    def test_user_of_one_company_cannot_act_in_another(self):
        with self.assertRaises(PermissionDenied):
            self.svc.create("acme", "usr@beta", self.asset, self.rev, "LinkedIn", "acme-li", "x")

    def test_list_and_filter(self):
        a = self.draft("a")["name"]
        self.draft("b")
        self.svc.cancel("acme", MGR, a)
        self.assertEqual([v["name"] for v in self.svc.list("acme", USER, "cancelled")], [a])
        with self.assertRaises(ValidationFailed):
            self.svc.list("acme", USER, "bogus")

    def test_views_hold_no_secret_fields(self):
        name, _ = self.go()
        view = self.svc.get("acme", USER, name)
        self.assertNotIn("approval_fingerprint", view)
        self.assertNotIn("idempotency_key", view)


class StateRules(unittest.TestCase):
    def test_terminal_states_have_no_exit(self):
        for status in ("published", "cancelled"):
            self.assertEqual(st.TRANSITIONS[status], frozenset())

    def test_every_status_has_a_row(self):
        self.assertEqual(set(st.TRANSITIONS), set(st.STATUSES))

    def test_fingerprint_changes_with_any_part(self):
        base = ("c", "a", 1, "LinkedIn", "acc", "text", "")
        self.assertEqual(st.fingerprint(*base), st.fingerprint(*base))
        for i, other in enumerate((("x",), ("x",), (2,), ("Facebook Page",), ("x",), ("other",), ("http://l",))):
            changed = list(base)
            changed[i] = other[0]
            self.assertNotEqual(st.fingerprint(*base), st.fingerprint(*changed), i)

    def test_metrics_snapshot(self):
        rows = [{"status": "failed", "modified": 990.0, "creation": 0},
                {"status": "scheduled", "scheduled_for": 100.0, "creation": 400.0, "modified": 400.0},
                {"status": "published", "creation": 0, "modified": 0}]
        snap = snapshot_from_rows(rows, 1000.0)
        self.assertEqual((snap["failed_last_24h"], snap["scheduled_overdue"], snap["total"]), (1, 1, 3))
        self.assertEqual(snap["by_status"]["published"], 1)
        self.assertEqual(snap["oldest_waiting_seconds"], 600)

    def test_metrics_from_service(self):
        w = new_publish_world(self)
        asset, rev = w.seed_approved("acme")
        w.pub.create("acme", USER, asset, rev, "LinkedIn", "acme-li", "x")
        self.assertEqual(w.pub.metrics("acme")["by_status"]["draft"], 1)
        self.assertEqual(w.pub.metrics("beta")["total"], 0)


if __name__ == "__main__":
    unittest.main()
