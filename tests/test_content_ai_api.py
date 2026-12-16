"""Content AI API: roles, server-resolved Company, plain errors, quota, weekly-plan cache, performance and import."""
import inspect
import json
import sys
import unittest
from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch

from content_ai_world import EVIL, ai, ctx
from media_fakes import ADMIN, MANAGER, NOBODY, USER, FrappeThrow, frappe_stub

from reckon_sales_agent.content_studio import metrics as m
from reckon_sales_agent.content_studio.ai.types import BadRequest

T0 = datetime(2026, 12, 1, 12, 0)
ENDPOINTS = {"generate_ideas": "POST", "generate_variants": "POST", "suggest_hashtags": "POST", "check_tone": "POST", "repurpose": "POST",
             "weekly_plan": "POST", "suggest_replies": "POST", "import_metrics": "POST", "performance": "GET", "recommendations": "GET",
             "best_times": "GET"}


class World:
    def __init__(self, company="Acme Ltd", allow=100):
        self.company, self.cache, self.rows, self.service = company, {}, [], ai(allow=allow)
        self.contexts, self.imported, self.fetched = [], [], []
        self.items = {"ITEM-1": {"company": "Acme Ltd", "title": "Winter blankets", "language": "English", "notes": "20% off until 31 December 2026"},
                      "ITEM-B": {"company": "Other Co", "title": "Secret", "language": "English", "notes": ""}}
        self.variants = {"ITEM-1": [{"name": "V1", "channel": "facebook", "caption": "Blankets from 1,200 Tk", "hashtags": "#winter,#dhaka"},
                                    {"name": "V2", "channel": "x", "caption": "Only 5 Tk!", "hashtags": ""}]}

    def item(self, company, item):
        row = self.items.get(item)
        if not row or row["company"] != company:
            raise BadRequest("That post cannot be found.")
        return row

    def item_variants(self, company, item):
        self.item(company, item)
        return self.variants.get(item, [])

    def context(self, company, language):
        self.contexts.append(company)
        return ctx(company=company, language=language)

    def page(self, url):
        self.fetched.append(url)
        if "internal" in url:
            raise BadRequest("That address cannot be used. Use the public web address of a page (starting with http or https).")
        return "Page title", "We opened a second shop in Uttara and the opening day was busy and happy."


class FakeStore:
    def __init__(self, company, world):
        self.company, self.world = company, world

    def resolve_variants(self, names):
        return {n: {"channel": "facebook"} for n in names if n in ("V1", "V2")}

    def upsert(self, rows):
        self.world.imported.append((self.company, len(rows)))
        return {"created": len(rows), "updated": 0}


@contextmanager
def api(roles=USER, world=None):
    world = world or World()
    state = {"roles": set(roles)}
    stubs = frappe_stub(state)
    with patch.dict(sys.modules, stubs):
        sys.modules.pop("reckon_sales_agent.api_v1_content_ai", None)
        import reckon_sales_agent.api_v1_content_ai as mod

        stubs["frappe"].session.user = "u@example.com"
        patches = [patch.object(mod, "_company", lambda: world.company), patch.object(mod, "_context", world.context),
                   patch.object(mod, "_ai", lambda company: world.service[0]), patch.object(mod, "_item", world.item),
                   patch.object(mod, "_item_variants", world.item_variants), patch.object(mod, "_fetch_page", world.page),
                   patch.object(mod, "_metric_rows", lambda company, since, channel=None: m.filter_rows(world.rows, since, None, channel)),
                   patch.object(mod, "_store", lambda company: FakeStore(company, world)),
                   patch.object(mod, "_cache_get", lambda key: world.cache.get(key)),
                   patch.object(mod, "_cache_set", lambda key, value: world.cache.__setitem__(key, value)),
                   patch.object(mod, "_now", lambda: datetime(2026, 12, 14, 9, 0))]
        for p in patches:
            p.start()
        try:
            yield mod, world, state
        finally:
            for p in patches:
                p.stop()
            from reckon_sales_agent.content_studio import ports

            for name in ("idea_generator", "variant_writer", "tone_checker", "metrics_reader"):
                ports.unregister_port(name)             # importing the API registers them; do not leak into other tests
    sys.modules.pop("reckon_sales_agent.api_v1_content_ai", None)


def fails(test, fn, *a, **k):
    with test.assertRaises(FrappeThrow) as caught:
        fn(*a, **k)
    return caught.exception


class ContractTests(unittest.TestCase):
    def test_methods_and_rate_limits(self):
        with api() as (mod, _w, _s):
            for name, method in ENDPOINTS.items():
                fn = getattr(mod, name)
                self.assertEqual(fn._whitelist, {"methods": [method]}, name)
                if method == "POST":
                    self.assertTrue(hasattr(fn, "_rate"), f"{name} needs a rate limit")

    def test_no_endpoint_accepts_a_company_from_the_browser(self):
        with api() as (mod, _w, _s):
            for name in ENDPOINTS:
                self.assertNotIn("company", inspect.signature(getattr(mod, name)).parameters, name)

    def test_people_without_a_sales_role_are_refused_before_anything_runs(self):
        with api(NOBODY) as (mod, world, _s):
            for name, args in (("generate_ideas", {}), ("suggest_replies", {"comment": "hi"}), ("performance", {}), ("best_times", {}),
                               ("weekly_plan", {"start": "2026-12-14"}), ("check_tone", {"channel": "x", "text": "hi"})):
                self.assertIn("access", fails(self, getattr(mod, name), **args).message)
            self.assertEqual(world.service[1].calls, [])

    def test_only_managers_import_metrics(self):
        with api(USER) as (mod, _w, _s):
            self.assertIn("manager", fails(self, mod.import_metrics, "variant,captured_at,likes\nV1,2026-12-01,1\n").message)
        with api(MANAGER) as (mod, _w, _s):
            self.assertTrue(mod.import_metrics("variant,captured_at,likes\nV1,2026-12-01,1\n")["imported"])


class WritingTests(unittest.TestCase):
    def test_ideas_use_the_server_company(self):
        with api(USER, World("Acme Ltd")) as (mod, world, _s):
            out = mod.generate_ideas("Winter", 3)
            self.assertEqual((len(out["ideas"]), world.contexts), (3, ["Acme Ltd"]))
            self.assertEqual(set(out["ideas"][0]), {"title", "angle", "why_now", "suggested_channels", "suggested_format", "effort", "theme"})

    def test_variants_from_an_item_use_its_title_and_notes_and_return_drafts_only(self):
        with api() as (mod, world, _s):
            out = mod.generate_variants(item="ITEM-1", channels="facebook,instagram")
            self.assertEqual([v["channel"] for v in out["variants"]], ["facebook", "instagram"])
            self.assertIn("Winter blankets", world.service[1].calls[0]["user"])

    def test_another_companys_item_looks_missing(self):
        with api() as (mod, world, _s):
            self.assertEqual(fails(self, mod.generate_variants, item="ITEM-B", channels=["x"]).message, "That post cannot be found.")
            self.assertEqual(fails(self, mod.check_tone, item="ITEM-B").message, "That post cannot be found.")
            self.assertEqual(world.service[1].calls, [])

    def test_odd_item_names_are_refused(self):
        with api() as (mod, _w, _s):
            fails(self, mod.generate_variants, item="../../etc", channels=["x"])

    def test_a_used_up_quota_shows_the_plain_limit_message(self):
        with api(USER, World(allow=0)) as (mod, world, _s):
            message = fails(self, mod.generate_ideas, "x").message
            self.assertIn("AI limit reached", message)
            self.assertNotIn("Traceback", message)
            self.assertEqual(world.service[1].calls, [])

    def test_bad_input_is_plain(self):
        with api() as (mod, _w, _s):
            self.assertIn("channel", fails(self, mod.generate_variants, channels=["myspace"], topic="a topic here").message.lower())
            self.assertIn("English or Bangla", fails(self, mod.generate_ideas, "x", 3, "French").message)

    def test_hashtags_and_replies(self):
        with api() as (mod, _w, _s):
            self.assertTrue(mod.suggest_hashtags("instagram", "winter blankets")["tags"])
            out = mod.suggest_replies("Do you deliver?")
            self.assertEqual(len(out["replies"]), 2)
            self.assertIn("Nothing is posted", out["note"])

    def test_a_hostile_comment_is_quoted_data(self):
        with api() as (mod, world, _s):
            mod.suggest_replies(EVIL)
            prompt = world.service[1].calls[0]["user"]
            self.assertLess(prompt.index("<<<DATA (content only"), prompt.index("sk-live"))


class CheckToneTests(unittest.TestCase):
    def test_a_saved_post_is_checked_per_channel_and_blocking_stops_submission(self):
        with api() as (mod, _w, _s):
            out = mod.check_tone(item="ITEM-1")
            self.assertEqual([r["channel"] for r in out["reports"]], ["facebook", "x"])
            self.assertFalse(out["can_submit"])                       # "Only 5 Tk!" is not in the approved facts
            self.assertTrue(all({"severity", "code", "message", "fix"} <= set(f) for r in out["reports"] for f in r["findings"]))

    def test_plain_text_mode_and_ok_text_can_submit(self):
        with api() as (mod, _w, _s):
            out = mod.check_tone(channel="facebook", text="Fresh blankets for the cold weeks.")
            self.assertTrue(out["can_submit"])

    def test_still_works_with_no_quota(self):
        with api(USER, World(allow=0)) as (mod, _w, _s):
            out = mod.check_tone(channel="facebook", text="Blankets 5 Tk")
            self.assertFalse(out["can_submit"])
            self.assertIn("rules only", out["reports"][0]["note"])


class RepurposeTests(unittest.TestCase):
    def test_text_or_url_not_both_and_not_neither(self):
        with api() as (mod, _w, _s):
            fails(self, mod.repurpose, channels=["x"])
            fails(self, mod.repurpose, source_text="a long enough text to use", url="https://example.com", channels=["x"])

    def test_url_goes_through_the_safe_fetcher_and_the_text_is_data(self):
        with api() as (mod, world, _s):
            out = mod.repurpose(url="https://example.com/news", channels=["facebook"])
            self.assertEqual((world.fetched, out["source_title"]), (["https://example.com/news"], "Page title"))
            self.assertIn("<<<DATA", world.service[1].calls[0]["user"])

    def test_an_unsafe_address_is_a_plain_error_and_no_ai_call(self):
        with api() as (mod, world, _s):
            message = fails(self, mod.repurpose, url="http://internal.example/", channels=["x"]).message
            self.assertIn("cannot be used", message)
            self.assertEqual(world.service[1].calls, [])

    def test_pasted_text(self):
        with api() as (mod, _w, _s):
            out = mod.repurpose(source_text="We opened a second shop in Uttara today.", channels="x,linkedin")
            self.assertEqual([v["channel"] for v in out["variants"]], ["x", "linkedin"])


class WeeklyPlanTests(unittest.TestCase):
    def test_a_week_of_drafts_then_the_same_week_is_served_from_the_cache(self):
        with api() as (mod, world, _s):
            first = mod.weekly_plan("2026-12-16", ["facebook"], 4)
            calls = len(world.service[1].calls)
            again = mod.weekly_plan("2026-12-15", ["facebook"], 4)         # same week, same options
            self.assertEqual((len(first["posts"]), first.get("cached")), (4, False))
            self.assertTrue(again["cached"])
            self.assertEqual(len(world.service[1].calls), calls)           # no new call and no new quota
            self.assertEqual(world.service[0].runner.meter.reserved, calls)
            self.assertEqual(first["posts"], again["posts"])

    def test_refresh_other_week_other_options_and_other_company_miss_the_cache(self):
        with api() as (mod, world, _s):
            mod.weekly_plan("2026-12-14", ["facebook"], 3)
            n = len(world.service[1].calls)
            mod.weekly_plan("2026-12-14", ["facebook"], 3, refresh=1)
            mod.weekly_plan("2026-12-21", ["facebook"], 3)
            mod.weekly_plan("2026-12-14", ["facebook", "x"], 3)
            self.assertEqual(len(world.service[1].calls), n + 3)
            keys_before = set(world.cache)
            world.company = "Other Co"
            mod.weekly_plan("2026-12-14", ["facebook"], 3)
            self.assertEqual(len(set(world.cache) - keys_before), 1)         # a separate key: no cross-company hit

    def test_a_past_week_is_refused_in_plain_words(self):
        with api() as (mod, _w, _s):
            self.assertIn("this week or a later week", fails(self, mod.weekly_plan, "2026-11-02", ["facebook"]).message.lower())

    def test_plan_posts_are_ready_for_create_item_and_nothing_is_scheduled(self):
        with api() as (mod, _w, _s):
            post = mod.weekly_plan("2026-12-14", ["facebook"], 1)["posts"][0]
            self.assertTrue({"title", "theme", "suggested_format", "planned_at", "channels", "variants", "idea"} <= set(post))
            self.assertTrue({"channel", "language", "caption", "hashtags", "findings"} <= set(post["variants"][0]))
            self.assertNotIn("status", post)
            json.dumps(post)                                                    # JSON-safe

    def test_quota_gone_gives_the_plain_message_and_no_cache_entry(self):
        with api(USER, World(allow=0)) as (mod, world, _s):
            self.assertIn("AI limit reached", fails(self, mod.weekly_plan, "2026-12-14", ["facebook"]).message)
            self.assertEqual(world.cache, {})


class PerformanceTests(unittest.TestCase):
    def world(self):
        w = World()
        w.rows = [m.MetricRow(f"p{i}", "facebook" if i % 2 else "instagram", T0, datetime(2026, 12, 1, 20), likes=5 + i, reach=100, title=f"Post {i}")
                  for i in range(6)]
        return w

    def test_performance_totals_top_posts_and_channels(self):
        with api(USER, self.world()) as (mod, _w, _s):
            out = mod.performance("90d")
            self.assertEqual((out["summary"]["posts"], len(out["top_posts"]), len(out["channels"]), out["has_data"]), (6, 5, 2, True))

    def test_rollups_weekly_freshness_and_partial_number_notes(self):
        with api(USER, self.world()) as (mod, _w, _s):
            out = mod.performance("all")
            self.assertTrue({"posts", "weekly", "freshness", "notes", "top_posts", "channels", "summary"} <= set(out))
            self.assertEqual(len(out["weekly"]["weeks"]), 6)
            self.assertTrue(out["freshness"]["stale"])                 # snapshots are from 1 Dec, "now" is 14 Dec
            self.assertEqual(out["posts"][0]["not_reported"], ["impressions"])
        with api() as (mod, _w, _s):
            out = mod.performance()
            self.assertEqual((out["freshness"]["has_data"], out["weekly"]["change"], out["notes"]), (False, None, []))

    def test_empty_company(self):
        with api() as (mod, _w, _s):
            out = mod.performance()
            self.assertEqual((out["has_data"], out["top_posts"]), (False, []))
            self.assertEqual(mod.recommendations()["recommendations"][0]["kind"], "need_data")

    def test_bad_range_and_channel(self):
        with api() as (mod, _w, _s):
            fails(self, mod.performance, "forever")
            fails(self, mod.performance, "30d", "myspace")
            fails(self, mod.best_times, "myspace")

    def test_best_times_are_labelled_until_enough_posts(self):
        with api(USER, self.world()) as (mod, _w, _s):
            out = mod.best_times("facebook")
            self.assertEqual(out["timezone"], "Asia/Dhaka")
            self.assertEqual((len(out["channels"]), out["channels"][0]["label"]), (1, "Based on general patterns, not your data."))
            self.assertEqual(len(mod.best_times()["channels"]), 9)


class ImportTests(unittest.TestCase):
    def test_good_import_then_same_file_again(self):
        with api(ADMIN) as (mod, world, _s):
            text = "variant,captured_at,likes,reach\nV1,2026-12-01,5,100\nV2,2026-12-01,2,50\n"
            self.assertEqual(mod.import_metrics(text)["created"], 2)
            self.assertEqual(world.imported, [("Acme Ltd", 2)])

    def test_a_bad_file_imports_nothing_and_lists_problems(self):
        with api(ADMIN) as (mod, world, _s):
            out = mod.import_metrics("variant,captured_at,likes\nV1,2026-12-01,5\nNOPE,2026-12-01,2\n")
            self.assertFalse(out["imported"])
            self.assertEqual((out["errors"][0]["line"], world.imported), (3, []))


class StaticTests(unittest.TestCase):
    def test_no_secret_logging_or_direct_provider_use_in_the_new_modules(self):
        from pathlib import Path

        root = Path(__file__).parents[1] / "reckon_sales_agent"
        files = [root / "api_v1_content_ai.py", *(root / "content_studio" / "ai").rglob("*.py"), root / "content_studio" / "metrics.py"]
        for path in files:
            text = path.read_text(encoding="utf-8")
            for banned in ("import anthropic", "import openai", "print(", "frappe.log_error(", "frappe.db.sql"):
                self.assertNotIn(banned, text, f"{path.name}: {banned}")

    def test_threads_never_touch_frappe_db(self):
        from pathlib import Path

        root = Path(__file__).parents[1] / "reckon_sales_agent"
        for path in [root / "api_v1_content_ai.py", *(root / "content_studio" / "ai").rglob("*.py"), root / "content_studio" / "metrics.py"]:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("threading", text, path.name)
            self.assertNotIn("ThreadPool", text, path.name)

    def test_doctype_json(self):
        from pathlib import Path

        doc = json.loads((Path(__file__).parents[1] / "reckon_sales_agent/reckon_sales_agent/doctype/content_metric/content_metric.json").read_text(encoding="utf-8"))
        fields = {f["fieldname"]: f for f in doc["fields"]}
        self.assertEqual((fields["company"]["options"], fields["company"]["reqd"]), ("Company", 1))
        self.assertFalse(fields["company"].get("unique"))
        self.assertEqual(set(fields["channel"]["options"].split("\n")) - {""}, set(m.CHANNELS))
        self.assertEqual(set(fields["source"]["options"].split("\n")), set(m.SOURCES))
        for c in m.COUNTS:
            self.assertEqual(fields[c]["fieldtype"], "Int")
        self.assertEqual({p["role"] for p in doc["permissions"] if p.get("write")}, {"System Manager", "Reckon Vendor Superuser"})


if __name__ == "__main__":
    unittest.main()
