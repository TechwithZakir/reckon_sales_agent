"""Calendar, library, templates, ideas, weekly plan, hub summary and the channel rules (no bench)."""
import unittest

from content_world import ContentWorld

from reckon_sales_agent.content_studio import calendar as cal
from reckon_sales_agent.content_studio import channel_rules as cr
from reckon_sales_agent.content_studio import library, plan, templates
from reckon_sales_agent.content_studio.ports import Idea, PlannedItem, VariantDraft
from reckon_sales_agent.contracts.errors import SalesAgentError

DAY = 86400


class Base(unittest.TestCase):
    def setUp(self):
        self.w = ContentWorld()
        self.addCleanup(self.w.cleanup)
        self.svc, self.d = self.w.svc, self.w.deps

    def code(self, fn, *a, **k):
        with self.assertRaises(SalesAgentError) as ctx:
            fn(*a, **k)
        return ctx.exception.code


class CalendarTests(Base):
    def entries(self, company="acme", user="usr@acme", days=30, **kw):
        out = self.svc.calendar(company, user, self.w.now - DAY, self.w.now + days * DAY, **kw)
        return out["entries"]

    def test_drafts_show_at_their_planned_time_and_scheduled_posts_at_their_scheduled_time(self):
        self.svc.create_item("acme", "usr@acme", "Draft idea", planned_at=self.w.now + 2 * DAY, variants=[self.w.fb_post()])
        name = self.w.approved_item(variants=[self.w.fb_post(media=True)], title="Scheduled one")
        self.svc.schedule_item("acme", "mgr@acme", name, self.w.now + 3 * DAY)
        entries = self.entries()
        kinds = {e["title"]: (e["when_kind"], e["status"], e["can_reschedule"]) for e in entries}
        self.assertEqual(kinds["Draft idea"], ("planned", "Draft", True))
        self.assertEqual(kinds["Scheduled one"], ("scheduled", "Scheduled", True))
        self.assertTrue(all(e["when"].endswith("Z") for e in entries))

    def test_entries_carry_what_a_move_must_send_so_a_stale_screen_is_refused(self):
        name = self.svc.create_item("acme", "usr@acme", "Moveable", planned_at=self.w.now + 2 * DAY,
                                    variants=[self.w.fb_post()])["name"]
        entry = next(e for e in self.entries() if e["item"] == name)
        self.assertIsInstance(entry["revision"], int)
        self.assertIn("modified", entry)
        self.svc.reschedule("acme", "usr@acme", name, self.w.now + 3 * DAY, revision=entry["revision"])
        self.assertEqual(self.code(self.svc.reschedule, "acme", "usr@acme", name, self.w.now + 4 * DAY,
                                   revision=entry["revision"] + 1), "content_stale")

    def test_items_without_any_time_are_not_on_the_calendar_and_cancelled_ones_are_hidden(self):
        self.svc.create_item("acme", "usr@acme", "No time", variants=[self.w.fb_post()])
        gone = self.svc.create_item("acme", "usr@acme", "Gone", planned_at=self.w.now + DAY)["name"]
        self.svc.cancel_item("acme", "usr@acme", gone)
        self.assertEqual(self.entries(), [])

    def test_filters_and_company_isolation(self):
        self.svc.create_item("acme", "usr@acme", "A", planned_at=self.w.now + DAY, campaign="Eid",
                             variants=[self.w.fb_post(), {"channel": "linkedin", "account": "acme-li", "caption": "x"}])
        self.svc.create_item("beta", "usr@beta", "B", planned_at=self.w.now + DAY, variants=[self.w.fb_post("beta")])
        self.assertEqual(len(self.entries()), 2)
        self.assertEqual([e["channel"] for e in self.entries(channel="linkedin")], ["linkedin"])
        self.assertEqual(len(self.entries(campaign="Eid")), 2)
        self.assertEqual(self.entries(campaign="Other"), [])
        self.assertEqual([e["title"] for e in self.entries("beta", "usr@beta")], ["B"])

    def test_the_range_is_limited_and_must_be_ordered(self):
        self.assertEqual(self.code(self.svc.calendar, "acme", "usr@acme", self.w.now, self.w.now + 63 * DAY), "content_range_too_long")
        self.assertEqual(self.code(self.svc.calendar, "acme", "usr@acme", self.w.now, self.w.now - 5), "content_time_invalid")
        self.assertEqual(self.code(self.svc.calendar, "acme", "usr@acme", self.w.now, self.w.now + DAY, channel="myspace"),
                         "content_invalid_channel")

    def test_old_social_posts_are_merged_read_only_with_a_legacy_flag(self):
        self.d.legacy.posts.append({"company": "acme", "name": "SSP-1", "title": "Old post", "status": "Scheduled",
                                    "scheduled_at": self.w.now + DAY, "content": "Old text",
                                    "targets": [{"platform": "Facebook Page", "account_label": "Page"},
                                                {"platform": "LinkedIn", "account_label": "Co"}]})
        self.d.legacy.posts.append({"company": "beta", "name": "SSP-2", "title": "Theirs", "status": "Scheduled",
                                    "scheduled_at": self.w.now + DAY, "content": "", "targets": []})
        legacy = [e for e in self.entries() if e["legacy"]]
        self.assertEqual([(e["item"], e["channel"], e["can_reschedule"], e["kind"]) for e in legacy],
                         [("SSP-1", "facebook", False, "legacy"), ("SSP-1", "linkedin", False, "legacy")])
        self.assertEqual([e["channel"] for e in self.entries(channel="linkedin")], ["linkedin"])

    def test_time_helpers(self):
        self.assertEqual(cal.iso(0), None)
        self.assertEqual(cal.parse_time("2027-01-15", "Asia/Dhaka"), cal.parse_time("2027-01-14T18:00:00Z"))
        self.assertEqual(self.code(cal.parse_time, ""), "content_time_invalid")
        self.assertEqual(cal.zone("Not/AZone").utcoffset(None).total_seconds(), 6 * 3600)


class LibraryTests(Base):
    def test_only_approved_media_by_reference_and_only_the_companys_own(self):
        mine = self.w.seed_approved("acme")
        self.w.seed_revision("acme", approved=False)
        self.w.seed_approved("beta")
        out = library.library(self.d, "acme", "usr@acme", "media")
        self.assertEqual(out["total"], 1)
        entry = out["items"][0]
        self.assertEqual((entry["kind"], entry["media"]["asset"], entry["media"]["revision"]), ("media", mine[0], mine[1]))
        self.assertNotIn("drive", str(entry).lower())
        self.assertNotIn("http", str(entry).lower())

    def test_templates_captions_and_hashtag_sets(self):
        t = templates.save_template(self.d, "acme", "usr@acme", "Eid greeting", "caption", "Eid Mubarak from {business}!",
                                    channels=["facebook", "instagram"], language="Bangla", tags="eid, greeting")
        tp = templates.save_template(self.d, "acme", "usr@acme", "Weekly post", "post", "Hello {name}")
        h = templates.save_hashtag_set(self.d, "acme", "usr@acme", "Eid tags", "eid, #sale Eid", channel="facebook")
        self.assertEqual((t["kind"], t["tags"], t["language"], t["channels"]), ("caption", ["eid", "greeting"], "Bangla", ["facebook", "instagram"]))
        self.assertEqual(h["tags"], ["#eid", "#sale"])
        kinds = {e["kind"] for e in library.library(self.d, "acme", "usr@acme")["items"]}
        self.assertEqual(kinds, {"caption", "template", "hashtag_set"})
        self.assertEqual(library.library(self.d, "acme", "usr@acme", "caption")["total"], 1)
        self.assertEqual(library.library(self.d, "acme", "usr@acme", "template", q="weekly")["total"], 1)
        self.assertEqual(templates.render("Eid Mubarak from {business}! {other}", {"business": "Acme"}), "Eid Mubarak from Acme! {other}")
        self.assertEqual(tp["kind"], "template")

    def test_edit_in_place_and_delete(self):
        t = templates.save_template(self.d, "acme", "usr@acme", "One", "caption", "text")
        again = templates.save_template(self.d, "acme", "usr@acme", "Renamed", "caption", "new text", template=t["id"])
        self.assertEqual((again["id"], again["title"], again["text"]), (t["id"], "Renamed", "new text"))
        self.assertEqual(templates.delete_entry(self.d, "acme", "mgr@acme", "template", t["id"]), {"ok": True})
        self.assertEqual(library.library(self.d, "acme", "usr@acme", "caption")["total"], 0)

    def test_other_companies_templates_look_missing(self):
        t = templates.save_template(self.d, "acme", "usr@acme", "Mine", "caption", "text")
        h = templates.save_hashtag_set(self.d, "acme", "usr@acme", "Tags", "a")
        self.assertEqual(self.code(templates.delete_entry, self.d, "beta", "mgr@beta", "template", t["id"]), "content_not_found")
        self.assertEqual(self.code(templates.save_template, self.d, "beta", "usr@beta", "x", "caption", "y", template=t["id"]),
                         "content_not_found")
        self.assertEqual(self.code(templates.save_hashtag_set, self.d, "beta", "usr@beta", "x", "a", hashtag_set=h["id"]),
                         "content_not_found")
        self.assertEqual(self.code(library.apply_hashtag_set, self.d, "beta", h["id"]), "content_not_found")
        self.assertEqual(library.library(self.d, "beta", "usr@beta")["total"], 0)

    def test_invalid_input_is_refused(self):
        for args in (("", "caption", "x"), ("n", "poster", "x"), ("n", "caption", ""), ("n", "caption", "x" * 10001)):
            self.assertEqual(self.code(templates.save_template, self.d, "acme", "usr@acme", *args), "content_template_invalid")
        self.assertEqual(self.code(templates.save_hashtag_set, self.d, "acme", "usr@acme", "n", ""), "content_template_invalid")
        self.assertEqual(self.code(library.library, self.d, "acme", "usr@acme", "videos"), "content_template_invalid")
        self.assertEqual(self.code(templates.delete_entry, self.d, "acme", "mgr@acme", "media", "x"), "content_template_invalid")

    def test_applying_a_hashtag_set_counts_a_use(self):
        h = templates.save_hashtag_set(self.d, "acme", "usr@acme", "Tags", "a b")
        self.assertEqual(library.apply_hashtag_set(self.d, "acme", h["id"]), ["#a", "#b"])
        self.assertEqual(self.d.repo.get("hashtags", h["id"])["usage_count"], 1)

    def test_paging(self):
        for i in range(5):
            templates.save_template(self.d, "acme", "usr@acme", f"T{i}", "caption", "x")
        page = library.library(self.d, "acme", "usr@acme", "caption", page=2, page_size=2)
        self.assertEqual((len(page["items"]), page["total"], page["has_more"]), (2, 5, True))


class PlanTests(Base):
    def test_ideas_are_saved_once_and_can_become_posts(self):
        names = plan.save_ideas(self.d, "acme", "usr@acme", [Idea("Eid offer", suggested_channels=("facebook", "bogus")),
                                                             Idea("eid offer"), Idea("")])
        self.assertEqual(len(names), 1)
        self.assertEqual(plan.save_ideas(self.d, "acme", "usr@acme", [Idea("Eid offer")]), [])
        board = plan.list_ideas(self.d, "acme", "usr@acme")
        self.assertEqual(board["items"][0]["suggested_channels"], ["facebook"])
        item = self.svc.create_item("acme", "usr@acme", "From idea", idea=names[0])
        self.assertEqual(item["idea"], names[0])
        self.assertEqual(plan.list_ideas(self.d, "acme", "usr@acme", "Used")["total"], 1)
        self.assertEqual(self.code(plan.set_idea_status, self.d, "acme", "usr@acme", names[0], "Dismissed"), "content_not_editable")
        self.assertEqual(self.code(self.svc.create_item, "beta", "usr@beta", "x", idea=names[0]), "content_not_found")

    def test_dismiss_and_isolation(self):
        name = plan.create_idea(self.d, "acme", "usr@acme", "Manual idea", suggested_channels=["x"])["name"]
        self.assertEqual(plan.set_idea_status(self.d, "acme", "usr@acme", name, "Dismissed")["status"], "Dismissed")
        self.assertEqual(self.code(plan.set_idea_status, self.d, "beta", "usr@beta", name, "Saved"), "content_not_found")
        self.assertEqual(self.code(plan.set_idea_status, self.d, "acme", "usr@acme", name, "Used"), "content_template_invalid")
        self.assertEqual(plan.list_ideas(self.d, "beta", "usr@beta")["total"], 0)

    def test_a_weekly_plan_makes_only_drafts_marked_as_ai_written(self):
        planned = [PlannedItem("Monday post", "2027-01-18T10:00:00", (VariantDraft("facebook", "Hello", ("#a",)),
                                                                     VariantDraft("linkedin", "Hi there")), idea="")
                   for _ in range(3)] + [PlannedItem("Bad", "2027-01-18T10:00:00", (VariantDraft("myspace", "x"),))]
        names = plan.save_weekly_plan(self.svc, "acme", "usr@acme", "2027-01-18", planned)
        self.assertEqual(len(names), 3)
        for n in names:
            view = self.svc.get_item("acme", "usr@acme", n)
            self.assertEqual((view["status"], view["ai_generated"], view["human_reviewed"]), ("Draft", True, False))
            self.assertEqual(view["variants"][0]["status"], "Draft")
        self.assertEqual(self.d.text_posts.posts, {})
        self.assertEqual(self.code(plan.save_weekly_plan, self.svc, "acme", "usr@acme", "2027-01-18",
                                   [PlannedItem("Bad", "2027-01-18", (VariantDraft("myspace", "x"),))]), "content_invalid_channel")

    def test_hub_summary_counts_and_lists(self):
        self.svc.create_item("acme", "usr@acme", "d")
        p = self.svc.create_item("acme", "usr@acme", "p", variants=[self.w.fb_post()])["name"]
        self.svc.submit_for_approval("acme", "usr@acme", p)
        s = self.w.approved_item(title="s")
        self.svc.schedule_item("acme", "mgr@acme", s, self.w.now + 2 * DAY)
        plan.save_ideas(self.d, "acme", "usr@acme", [Idea("Idea")])
        hub = plan.hub_summary(self.svc, "acme", "mgr@acme")
        self.assertEqual({k: hub["counts"][k] for k in ("drafts", "pending_approval", "scheduled_next_7_days", "failed", "ideas_new")},
                         {"drafts": 1, "pending_approval": 1, "scheduled_next_7_days": 1, "failed": 0, "ideas_new": 1})
        self.assertTrue(hub["can_approve"])
        self.assertEqual([i["title"] for i in hub["pending"]], ["p"])
        by = {c["channel"]: c for c in hub["channels"]}
        self.assertEqual((by["facebook"]["state"], by["x"]["state"]), ("connected", "by_hand"))
        self.assertEqual(by["facebook"]["accounts"], [{"account": "acme-fb", "label": "acme Facebook"}])
        self.assertFalse(plan.hub_summary(self.svc, "acme", "usr@acme")["can_approve"])
        self.assertEqual(plan.hub_summary(self.svc, "beta", "usr@beta")["counts"]["drafts"], 0)

    def test_hub_does_not_say_connected_when_every_account_needs_reconnect(self):
        for row in self.d.accounts.rows:
            if row["company"] == "acme" and row["platform"] == "Facebook Page":
                row["needs_reconnect"] = True
        by = {c["channel"]: c for c in plan.hub_summary(self.svc, "acme", "mgr@acme")["channels"]}
        self.assertEqual(by["facebook"]["state"], "needs_reconnect")
        self.d.accounts.add("acme", "acme-fb2", "Facebook Page", "Second page")
        by = {c["channel"]: c for c in plan.hub_summary(self.svc, "acme", "mgr@acme")["channels"]}
        self.assertEqual(by["facebook"]["state"], "connected")

    def test_request_media_asks_for_confirmation_first(self):
        name = self.svc.create_item("acme", "usr@acme", "Eid", variants=[self.w.fb_post()])["name"]
        first = self.svc.request_media("acme", "usr@acme", name, "image")
        self.assertTrue(first["needs_confirm"])
        self.assertEqual(self.d.media_requests.jobs, [])
        second = self.svc.request_media("acme", "usr@acme", name, "image", confirm=True)
        self.assertEqual(second["job_id"], "JOB-1")
        self.assertEqual(self.svc.get_item("acme", "usr@acme", name)["media_requests"][0]["job_id"], "JOB-1")
        video = self.svc.request_media("acme", "usr@acme", name, "video", confirm=True)
        self.assertEqual(video["open_page"], "video-studio")
        self.assertEqual(len(self.d.media_requests.jobs), 1)
        self.d.media_requests.available = False
        self.assertEqual(self.code(self.svc.request_media, "acme", "usr@acme", name, "image", True), "content_confirm_needed")
        self.assertEqual(self.code(self.svc.request_media, "acme", "usr@acme", name, "gif"), "content_template_invalid")

    def test_attach_media_replaces_on_single_picture_channels(self):
        name = self.svc.create_item("acme", "usr@acme", "Eid", variants=[self.w.fb_post(),
                                                                         {"channel": "linkedin", "account": "acme-li", "caption": "x"}])["name"]
        p1, p2 = self.w.picture(), self.w.picture()
        self.svc.attach_media("acme", "usr@acme", name, p1["asset"], p1["revision"], "linkedin")
        view = self.svc.attach_media("acme", "usr@acme", name, p2["asset"], p2["revision"], "linkedin")
        by = {v["channel"]: v for v in view["variants"]}
        self.assertEqual([m["asset"] for m in by["linkedin"]["media"]], [p2["asset"]] if cr.rule("linkedin").max_media <= 1 else [p1["asset"], p2["asset"]])
        self.assertEqual(by["facebook"]["media"], [])
        self.assertEqual(self.code(self.svc.attach_media, "acme", "usr@acme", name, p1["asset"], 1, "x"), "content_invalid_channel")


class ChannelRuleTests(unittest.TestCase):
    def issues(self, channel, **kw):
        return {i.code: i.severity for i in cr.check_variant(channel, **kw)}

    def test_every_channel_has_rules_and_the_public_table_is_complete(self):
        self.assertEqual(set(cr.RULES), set(cr.CHANNELS))
        self.assertEqual([r["channel"] for r in cr.public_rules()], list(cr.CHANNELS))
        self.assertEqual({c for c in cr.CHANNELS if cr.RULES[c].publish_mode == "auto"}, {"facebook", "linkedin"})

    def test_x_has_a_280_limit_and_links_count_as_23(self):
        self.assertEqual(self.issues("x", caption="a" * 280)["warn" if False else "long"], "warn")
        self.assertEqual(self.issues("x", caption="a" * 281)["too_long"], "block")
        self.assertEqual(self.issues("x", caption="a" * 260, link="https://example.com")["too_long"], "block")

    def test_media_rules(self):
        self.assertEqual(self.issues("instagram", caption="hi")["media_required"], "block")
        self.assertNotIn("media_required", self.issues("instagram", caption="hi", media_kinds=["image"]))
        self.assertEqual(self.issues("tiktok", caption="hi", media_kinds=["image"])["media_kind"], "block")
        self.assertEqual(self.issues("facebook", caption="hi", media_kinds=["image"] * 11)["too_many_media"], "block")
        self.assertEqual(self.issues("facebook", caption="hi", media_kinds=["video"])["post_by_hand"], "warn")

    def test_titles_hashtags_and_links(self):
        self.assertEqual(self.issues("youtube_shorts", caption="x", media_kinds=["video"])["title_empty"], "block")
        self.assertEqual(self.issues("blog", caption="x", title="t" * 121)["title_too_long"], "block")
        self.assertEqual(self.issues("instagram", caption="x", hashtags=[f"#t{i}" for i in range(31)], media_kinds=["image"])["too_many_hashtags"], "block")
        self.assertEqual(self.issues("linkedin", caption="x", hashtags=[f"#t{i}" for i in range(8)])["many_hashtags"], "warn")
        self.assertEqual(self.issues("instagram", caption="x", link="https://a.b", media_kinds=["image"])["link_not_clickable"], "warn")
        self.assertEqual(self.issues("blog", caption="x", title="t", hashtags=["#a"])["hashtags_unused"], "warn")
        self.assertEqual(self.issues("facebook", caption="")["caption_empty"], "block")

    def test_hashtags_are_cleaned_and_composed_once(self):
        self.assertEqual(cr.clean_hashtags("#Eid, eid #সেল  x-y"), ["#Eid", "#সেল", "#xy"])
        self.assertEqual(cr.compose("Big #Eid sale", ["#eid", "#sale"]), "Big #Eid sale\n\n#sale")
        self.assertEqual(cr.compose("  ", []), "")

    def test_an_unknown_channel_is_refused(self):
        with self.assertRaises(SalesAgentError):
            cr.rule("myspace")


if __name__ == "__main__":
    unittest.main()
