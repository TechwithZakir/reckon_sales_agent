"""Media autopilot: pure rules, and the whole run on the real media and publishing services (in memory, no bench)."""
import json
import threading
import unittest
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from media_world import World
from publish_world import MemChannels, MemPolicy, MemPublications

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.media import autopilot_rules as rules
from reckon_sales_agent.media.autopilot import APPROVE_COMMENT, AutopilotService
from reckon_sales_agent.media.brand import BrandRules
from reckon_sales_agent.media.publishing.service import PublishingService

ROOT = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
HOUR = 3600


def dhaka(text):
    return datetime.fromisoformat(text).replace(tzinfo=rules.zone("Asia/Dhaka")).timestamp()


class RuleTests(unittest.TestCase):
    def test_slot_is_the_post_time_in_the_chosen_zone(self):
        self.assertEqual(rules.slot_epoch(datetime(2027, 1, 15).date(), 0, "10:00", "Asia/Dhaka"),
                         dhaka("2027-01-15T10:00"))
        self.assertEqual(rules.slot_epoch(datetime(2027, 1, 15).date(), 2, "10:00", "Asia/Dhaka"),
                         dhaka("2027-01-15T16:00"))

    def test_slots_are_due_from_three_hours_before_and_not_from_before_switch_on(self):
        def due(now, since=0):
            return [(d, s) for d, s, _ in rules.due_slots(dhaka(now), "10:00", "Asia/Dhaka", 1, since)]

        self.assertEqual(due("2027-01-15T06:59"), [])
        self.assertEqual(due("2027-01-15T07:00"), [("2027-01-15", 0)])
        self.assertEqual(due("2027-01-15T13:00"), [("2027-01-15", 0)])
        self.assertEqual(due("2027-01-15T13:01"), [])
        self.assertEqual(due("2027-01-15T11:00", dhaka("2027-01-15T10:30")), [])
        self.assertEqual([d for d, _, _ in rules.due_slots(dhaka("2027-01-14T23:00"), "01:00", "Asia/Dhaka", 1, 0)],
                         ["2027-01-15"])

    def test_key_is_stable_and_per_company_day_and_slot(self):
        keys = {rules.item_key("a", "2027-01-15", 0), rules.item_key("b", "2027-01-15", 0),
                rules.item_key("a", "2027-01-16", 0), rules.item_key("a", "2027-01-15", 1)}
        self.assertEqual(len(keys), 4)
        self.assertEqual(rules.item_key("a", "2027-01-15", 0), rules.item_key("a", "2027-01-15", 0))
        self.assertLessEqual(len(next(iter(keys))), 64)

    def test_topics_rotate(self):
        topics = [{"brief": "one"}, {"brief": "two"}, {"brief": "three"}]
        seen = [rules.topic_for(topics, "2027-01-15", slot, 3)["brief"] for slot in range(3)]
        self.assertEqual(sorted(seen), ["one", "three", "two"])
        self.assertNotEqual(rules.topic_for(topics, "2027-01-15", 0, 1), rules.topic_for(topics, "2027-01-16", 0, 1))

    def test_anything_above_information_needs_a_person(self):
        clean = {"quality_status": "passed", "human_review_required": 0}
        self.assertEqual(rules.auto_approve_blockers(clean, "Fresh tea", "a cup of tea", None), [])
        self.assertTrue(rules.auto_approve_blockers({**clean, "quality_status": "needs_attention"}, "a", "b", None))
        self.assertTrue(rules.auto_approve_blockers({**clean, "quality_status": "not_run"}, "a", "b", None))
        self.assertTrue(rules.auto_approve_blockers({**clean, "human_review_required": 1}, "a", "b", None))
        brand = BrandRules(banned_claims=["cures all"])
        self.assertTrue(rules.auto_approve_blockers(clean, "It CURES ALL", "tea", brand))

    def test_settings_are_checked(self):
        good = {"enabled": 1, "facebook_account": "x", "topics": [{"brief": "a cup of tea", "caption": "Tea"}]}
        out = rules.clean_settings(good, None, 5000)
        self.assertEqual((out["posts_per_day"], out["post_time"], out["time_zone"], out["auto_approve"]),
                         (1, "10:00", "Asia/Dhaka", 0))
        for change in ({"posts_per_day": 4}, {"posts_per_day": "x"}, {"post_time": "25:00"}, {"time_zone": "Mars/Base"},
                       {"posts_per_day": 3, "post_time": "20:00"}, {"topics": []}, {"facebook_account": ""},
                       {"aspect_ratio": "2:3"}, {"topics": [{"brief": "a cup of tea", "caption": ""}]}):
            with self.assertRaises(ValidationFailed, msg=change):
                rules.clean_settings({**good, **change}, None, 5000)
        with self.assertRaises(ValidationFailed):
            rules.clean_settings(good, BrandRules(banned_claims=["tea"]), 5000)
        self.assertEqual(rules.clean_settings({**good, "enabled": 0, "auto_approve": 1}, None, 5000)["auto_approve"], 0)

    def test_outcome_of_the_posts(self):
        def out(*states):
            return rules.publication_outcome([{"status": x, "error": ""} for x in states])[0]

        self.assertEqual(out("pending_approval", "published"), "waiting_post_approval")
        self.assertEqual(out("scheduled", "published"), "posting")
        self.assertEqual(out("published", "failed"), "posted")
        self.assertEqual(out("failed"), "failed")
        self.assertEqual(out("cancelled"), "skipped")


class MemStore:
    def __init__(self):
        self.settings, self.items, self.locks = {}, {}, {}

    def get_setting(self, company):
        row = self.settings.get(company)
        return json.loads(json.dumps(row)) if row else None

    def save_setting(self, company, fields):
        self.settings.setdefault(company, {"company": company}).update(fields)

    def get_item(self, name):
        return dict(self.items[name]) if name in self.items else None

    def create_item(self, fields):
        if fields["item_key"] in self.items:
            raise ValueError("duplicate key")
        self.items[fields["item_key"]] = {"name": fields["item_key"], **fields}

    def update_item(self, name, **fields):
        self.items[name].update(fields)

    def open_items(self, company):
        return [dict(i) for i in self.items.values() if i["company"] == company and i["status"] in rules.OPEN_STATUSES]

    def list_items(self, company, limit):
        return [dict(i) for i in self.items.values() if i["company"] == company][:limit]

    @contextmanager
    def lock(self, company, wait):
        lock = self.locks.setdefault(company, threading.Lock())
        held = lock.acquire(blocking=False)
        try:
            yield held
        finally:
            if held:
                lock.release()

    def commit(self):
        pass

    def rollback(self):
        pass


SETTINGS = {"enabled": 1, "facebook_account": "acme-fb", "post_time": "16:00",
            "topics": [{"brief": "a cup of tea on a table", "caption": "Fresh tea today"}]}


class PostingWorld(World):
    """The Media Studio world plus the real publishing service (memory publications, channels and switches)."""

    def __init__(self):
        super().__init__(allow_fake=True)
        self.pubs = MemPublications(lambda: self.now)
        self.policy, self.chans, self.enqueued = MemPolicy(), MemChannels(), []
        for company in ("acme", "beta"):
            self.chans.accounts.add((company, "Facebook Page", f"{company}-fb"))
        self.pub = PublishingService(self.pubs, self.repo, self.checks, self.storage, self.workspaces, self.chans,
                                     self.policy, lambda name, delay: self.enqueued.append(name), allow_fake=True,
                                     clock=lambda: self.now)

    def run_all(self):
        while self.enqueued:
            self.pub.run_publication(self.enqueued.pop(0))


class RunTests(unittest.TestCase):
    def setUp(self):
        self.world = PostingWorld()
        self.addCleanup(self.world.cleanup)
        self.world.now = dhaka("2027-01-15T14:00")
        self.store = MemStore()
        self.auto = AutopilotService(self.store, self.world.service, self.world.pub, clock=lambda: self.world.now)

    def on(self, **change):
        return self.auto.save("acme", "mgr@acme", {**SETTINGS, **change})

    def item(self):
        self.assertEqual(len(self.store.items), 1)
        return next(iter(self.store.items.values()))

    def tick(self):
        outcome = self.auto.run("acme")
        self.world.run_queue()
        self.world.run_all()
        return outcome

    def publish_at_time(self):
        self.world.now = dhaka("2027-01-15T16:01")
        self.world.pub.publish_due()
        self.world.run_all()

    def jobs(self):
        return [j for j in self.world.repo.jobs.values() if j["company"] == "acme"]

    def posts(self):
        return list(self.world.pubs.rows.values())

    def test_off_by_default_and_automatic_approval_is_off_unless_asked(self):
        self.assertEqual(self.auto.run("acme"), "off")
        view = self.on()
        self.assertEqual((view["auto_approve"], view["auto_approve_by"]), (0, ""))

    def test_switching_on_automatic_approval_records_who_and_when(self):
        view = self.on(auto_approve=1)
        self.assertEqual((view["auto_approve_by"], view["auto_approve_on"]), ("mgr@acme", self.world.now))

    def test_only_a_manager_of_the_company_may_change_or_stop_it(self):
        for user in ("usr@acme", "mgr@beta"):
            with self.assertRaises(PermissionDenied):
                self.auto.save("acme", user, SETTINGS)
            with self.assertRaises(PermissionDenied):
                self.auto.stop("acme", user)

    def test_another_companys_account_is_refused(self):
        with self.assertRaises(ValidationFailed):
            self.on(facebook_account="beta-fb")

    def test_automatic_goes_from_topic_to_a_posted_picture(self):
        self.on(auto_approve=1)
        self.tick()                                   # makes the picture
        self.assertEqual(self.item()["status"], "generating")
        self.tick()                                   # approves it and schedules the post
        item = self.item()
        self.assertEqual(item["status"], "posting", item.get("message"))
        approval = self.world.repo.get_approval(item["asset"], item["revision"])
        self.assertEqual((approval["decided_by"], approval["comment"]), ("mgr@acme", APPROVE_COMMENT))
        post = self.posts()[0]
        self.assertEqual((post["approved_by"], post["status"], post["scheduled_for"]),
                         ("mgr@acme", "scheduled", dhaka("2027-01-15T16:00")))
        self.publish_at_time()
        self.tick()
        self.assertEqual(self.item()["status"], "posted", self.item().get("message"))

    def test_moving_the_post_time_earlier_does_not_post_at_once(self):
        self.on(auto_approve=1)
        self.world.now = dhaka("2027-01-15T14:30")
        self.on(auto_approve=1, post_time="12:00")
        self.auto.run("acme")
        self.assertEqual(self.store.items, {})

    def test_running_twice_never_makes_or_posts_twice(self):
        self.on(auto_approve=1)
        for _ in range(3):
            self.auto.run("acme")
            self.auto.run("acme")
            self.world.run_queue()
        self.assertEqual((len(self.jobs()), len(self.posts()), len(self.store.items)), (1, 1, 1))
        self.store.items.clear()                      # even if the item were lost, the job key returns the same job
        self.auto.run("acme")
        self.assertEqual(len(self.jobs()), 1)

    def test_a_run_that_cannot_get_the_lock_does_nothing(self):
        self.on()
        with self.store.lock("acme", 0):
            self.assertEqual(self.auto.run("acme"), "busy")
        self.assertEqual(self.store.items, {})

    def test_without_automatic_approval_picture_and_post_wait_for_a_person(self):
        self.on()
        self.tick()
        self.tick()
        item = self.item()
        self.assertEqual(item["status"], "waiting_approval")
        self.assertEqual((self.world.repo.approvals, self.posts()), ({}, []))
        self.world.service.decide_approval("acme", "mgr@acme", item["asset"], item["revision"], "approve")
        self.tick()
        self.assertEqual(self.item()["status"], "waiting_post_approval")
        self.assertEqual([p["status"] for p in self.posts()], ["pending_approval"])
        self.publish_at_time()
        self.assertEqual([p["status"] for p in self.posts()], ["pending_approval"])

    def test_a_picture_with_a_warning_is_left_for_a_person(self):
        self.on(auto_approve=1, topics=[{"brief": 'a poster with the words "Big sale"', "caption": "Sale"}])
        self.tick()
        self.tick()
        self.assertEqual(self.item()["status"], "waiting_approval", self.item().get("message"))
        self.assertIn("Waiting for a person", self.item()["message"])
        self.assertEqual(self.world.repo.approvals, {})

    def test_it_stops_when_the_person_loses_the_permission(self):
        self.on(auto_approve=1)
        self.tick()
        self.world.checks.users["mgr@acme"] = ("acme", "user")
        self.assertEqual(self.auto.run("acme"), "stopped")
        setting = self.store.get_setting("acme")
        self.assertEqual((setting["enabled"], setting["auto_approve"]), (0, 0))
        self.assertIn("can no longer approve", setting["last_problem"])
        self.assertEqual((self.world.repo.approvals, self.posts()), ({}, []))

    def test_kill_switch_vendor_switch_and_subscription_pause_everything(self):
        self.on(auto_approve=1)
        self.world.policy.kill.add("acme")
        self.assertEqual(self.auto.run("acme"), "paused")
        self.world.policy.kill.clear()
        self.world.policy.enabled = False
        self.assertEqual(self.auto.run("acme"), "paused")
        self.world.policy.enabled = True
        self.world.checks.entitled_companies.discard("acme")
        self.assertEqual(self.auto.run("acme"), "paused")
        self.assertEqual((self.jobs(), self.store.items), ([], {}))
        self.assertIn("subscription", self.store.get_setting("acme")["last_problem"])

    def test_over_budget_is_recorded_once_and_not_retried(self):
        self.world.service.settings.default_monthly_budget = 0.000001
        self.on()
        self.auto.run("acme")
        self.auto.run("acme")
        item = self.item()
        self.assertEqual(item["status"], "failed", item.get("message"))
        self.assertIn("budget", item["message"].lower())
        self.assertLessEqual(len(self.jobs()), 1)

    def test_stop_cancels_what_has_not_been_sent(self):
        self.on(auto_approve=1)
        self.tick()
        self.tick()
        view = self.auto.stop("acme", "mgr@acme")
        self.assertEqual((view["enabled"], view["history"][0]["status"]), (0, "stopped"))
        self.assertEqual([p["status"] for p in self.posts()], ["cancelled"])
        self.publish_at_time()
        self.assertEqual(self.auto.run("acme"), "off")
        self.assertEqual([p["status"] for p in self.posts()], ["cancelled"])

    def test_switching_automatic_approval_off_cancels_the_waiting_post(self):
        self.on(auto_approve=1)
        self.tick()
        self.tick()
        self.on(auto_approve=0)
        self.assertEqual([p["status"] for p in self.posts()], ["cancelled"])
        self.assertEqual(self.item()["status"], "stopped")

    def test_an_item_nobody_approves_is_closed(self):
        self.on()
        self.tick()
        self.tick()
        self.world.now += 60 * HOUR
        self.auto.run("acme")
        first = sorted(self.store.items.values(), key=lambda i: i["scheduled_for"])[0]
        self.assertEqual(first["status"], "skipped")


class WiringTests(unittest.TestCase):
    def test_scheduled_and_the_page_is_loaded_after_the_helpers(self):
        hooks = (ROOT / "hooks.py").read_text(encoding="utf-8")
        self.assertIn("reckon_sales_agent.media.autopilot_frappe.run_all", hooks)
        js = (ROOT / "reckon_sales_agent/page/media_studio/media_studio.js").read_text(encoding="utf-8")
        self.assertLess(js.index("rsa_media.js"), js.index("rsa_autopilot.js"))

    def test_item_name_is_the_day_and_slot_key(self):
        path = ROOT / "reckon_sales_agent/doctype/media_autopilot_item/media_autopilot_item.json"
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["autoname"], "field:item_key")


if __name__ == "__main__":
    unittest.main()
