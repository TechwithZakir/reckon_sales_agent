"""Content metrics: aggregation, top posts, channel comparison, best times, recommendations, strict CSV import and the
Company-scoped store (no bench: Frappe is replaced by a tiny recording stub)."""
import sys
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from reckon_sales_agent.content_studio import metrics as m

T0 = datetime(2026, 12, 1, 12, 0)


def row(variant="v1", channel="facebook", posted=None, captured=T0, source="api", **counts):
    return m.MetricRow(variant, channel, captured, posted, source=source, **counts)


class AggregationTests(unittest.TestCase):
    def test_the_latest_snapshot_of_each_post_counts_once(self):
        rows = [row("a", likes=1, reach=10), row("a", captured=T0 + timedelta(days=1), likes=5, reach=20), row("b", likes=2, reach=10)]
        latest = {r.variant: r for r in m.latest_per_variant(rows)}
        self.assertEqual((latest["a"].likes, len(latest)), (5, 2))

    def test_engagement_and_rate(self):
        r = row(likes=3, comments=2, shares=1, saves=1, clicks=3, reach=100, impressions=500)
        self.assertEqual((m.engagement(r), m.rate(r)), (10, 0.1))
        self.assertEqual(m.rate(row()), 0.0)                            # no division by zero

    def test_top_posts_order_and_limit_and_skip_unseen(self):
        rows = [row("a", likes=5, reach=100), row("b", likes=50, reach=100, title="Best"), row("c", likes=9), row("d", likes=7, reach=10)]
        top = m.top_posts(rows, 2)
        self.assertEqual([t["variant"] for t in top], ["b", "d"])
        self.assertEqual(top[0]["title"], "Best")

    def test_channel_comparison(self):
        rows = [row("a", "facebook", likes=10, reach=100), row("b", "facebook", likes=10, reach=100),
                row("c", "instagram", likes=30, reach=100)]
        comparison = m.channel_comparison(rows)
        self.assertEqual([c["channel"] for c in comparison], ["instagram", "facebook"])
        self.assertEqual((comparison[1]["posts"], comparison[1]["engagement_rate"]), (2, 0.1))

    def test_filter_by_range_and_channel(self):
        rows = [row("a", posted=T0), row("b", "x", posted=T0 - timedelta(days=40)), row("c", captured=T0 - timedelta(days=60))]
        self.assertEqual({r.variant for r in m.filter_rows(rows, T0 - timedelta(days=30))}, {"a"})
        self.assertEqual({r.variant for r in m.filter_rows(rows, channel="x")}, {"b"})

    def test_best_hashtags_need_three_posts(self):
        rows = [row(f"p{i}", likes=i + 1, reach=10, hashtags=("winter", "rare") if i == 0 else ("winter",)) for i in range(4)]
        self.assertEqual(m.best_hashtags(rows), ["winter"])

    def test_empty_inputs_are_safe(self):
        self.assertEqual((m.top_posts([]), m.channel_comparison([])), ([], []))
        self.assertEqual(m.summary([])["posts"], 0)


class BestTimeTests(unittest.TestCase):
    def posts(self, n, channel="facebook", hour=20):
        base = datetime(2026, 10, 4, hour - 6)   # naive UTC; a Sunday in Dhaka
        return [row(f"{channel}{i}", channel, posted=base + timedelta(days=7 * (i % 4)), likes=10 + i, reach=100) for i in range(n)]

    def test_under_twenty_posts_uses_the_general_table_with_its_label(self):
        out = m.best_times(self.posts(19), ["facebook"])[0]
        self.assertEqual((out["basis"], out["label"]), ("general", "Based on general patterns, not your data."))
        self.assertEqual(out["posts_needed"], 1)
        self.assertTrue(out["slots"] and out["slots"][0]["time"])

    def test_twenty_posts_switch_to_the_companys_own_data(self):
        out = m.best_times(self.posts(20), ["facebook"])[0]
        self.assertEqual((out["basis"], out["label"]), ("own", "Based on your own posts."))
        self.assertEqual((out["slots"][0]["day"], out["slots"][0]["time"]), ("Sunday", "20:00"))

    def test_the_threshold_is_per_channel(self):
        out = {t["channel"]: t["basis"] for t in m.best_times(self.posts(20) + self.posts(3, "x"), ["facebook", "x"])}
        self.assertEqual(out, {"facebook": "own", "x": "general"})

    def test_every_channel_has_documented_defaults_in_dhaka_hours(self):
        self.assertEqual(set(m.DEFAULT_TIMES), set(m.CHANNELS))
        for slots in m.DEFAULT_TIMES.values():
            for weekday, hhmm in slots:
                self.assertIn(weekday, range(7))
                self.assertRegex(hhmm, r"^([01]\d|2[0-3]):[0-5]\d$")
        self.assertEqual(len(m.best_times([], None)), len(m.CHANNELS))

    def test_times_are_read_as_dhaka_time(self):
        self.assertEqual(m.to_dhaka(datetime(2026, 10, 4, 14, 0)).hour, 20)          # naive means UTC
        self.assertEqual(m.to_dhaka(datetime(2026, 10, 4, 14, 0, tzinfo=m.timezone.utc)).hour, 20)


class RecommendationTests(unittest.TestCase):
    def test_little_data_gives_one_honest_line(self):
        out = m.recommendations([row("a", likes=1, reach=10)])
        self.assertEqual([r["kind"] for r in out], ["need_data"])
        self.assertIn("only 1 posts", out[0]["text"])

    def test_enough_data_names_the_best_and_the_weak_channel(self):
        rows = [row(f"f{i}", "facebook", likes=2, reach=100) for i in range(4)] + \
               [row(f"i{i}", "instagram", likes=20, reach=100, title="Reel") for i in range(4)]
        kinds = [r["kind"] for r in m.recommendations(rows)]
        self.assertIn("best_channel", kinds)
        self.assertIn("weak_channel", kinds)
        self.assertIn("repeat_winner", kinds)

    def test_nothing_is_invented_when_numbers_are_flat(self):
        rows = [row(f"p{i}", "facebook", likes=5, reach=100) for i in range(6)]
        self.assertEqual([r["kind"] for r in m.recommendations(rows)], ["steady"])


GOOD = "variant,captured_at,likes,reach\nV1,2026-12-01 10:00,5,100\nV2,2026-12-02,7,200\n"
KNOWN = {"V1": {"channel": "facebook", "title": "t", "posted_at": datetime(2026, 11, 30, 20)}, "V2": {"channel": "x"}}


def resolver(names):
    return {n: KNOWN[n] for n in names if n in KNOWN}


class CsvTests(unittest.TestCase):
    def test_times_typed_in_the_file_are_bangladesh_time_stored_as_utc(self):
        result = m.parse_csv("variant,captured_at,posted_at,likes\nV1,2026-12-01 10:00,2026-12-01 03:00,1\n", resolver)
        self.assertEqual((result.rows[0].captured_at, result.rows[0].posted_at), (datetime(2026, 12, 1, 4, 0), datetime(2026, 11, 30, 21, 0)))

    def test_a_good_file_is_parsed_with_the_channel_taken_from_the_variant(self):
        result = m.parse_csv(GOOD, resolver)
        self.assertTrue(result.ok)
        self.assertEqual([(r.variant, r.channel, r.likes, r.source) for r in result.rows], [("V1", "facebook", 5, "csv"), ("V2", "x", 7, "csv")])

    def test_any_bad_row_means_nothing_is_imported_and_every_problem_is_listed(self):
        text = "variant,captured_at,likes\nV1,2026-12-01,5\nNOPE,2026-12-01,1\nV2,yesterday,2\nV1,2026-12-01,-3\nV1,2026-12-01,1e9x\n"
        result = m.parse_csv(text, resolver)
        self.assertEqual((result.rows, [e.line for e in result.errors]), ([], [3, 4, 5, 6]))
        self.assertTrue(all(e.message and "Traceback" not in e.message for e in result.errors))

    def test_the_row_cap(self):
        text = "variant,captured_at,likes\n" + "V1,2026-12-01,1\n" * 11
        result = m.parse_csv(text, resolver, max_rows=10)
        self.assertFalse(result.ok)
        self.assertIn("Too many rows", result.errors[0].message)
        self.assertEqual(m.MAX_CSV_ROWS, 1000)

    def test_the_size_cap(self):
        self.assertFalse(m.parse_csv("variant,captured_at,likes\n" + "V1,2026-12-01,1\n" * 40000, resolver).ok)

    def test_header_must_be_known_unique_and_complete(self):
        for text in ("", "variant,captured_at\nV1,2026-12-01\n", "variant,likes\nV1,1\n", "variant,captured_at,likes,secret\nV1,2026-12-01,1,2\n",
                     "variant,variant,captured_at,likes\nV1,V1,2026-12-01,1\n"):
            self.assertFalse(m.parse_csv(text, resolver).ok, text)

    def test_wrong_column_count_formulas_and_odd_names(self):
        for text in ("variant,captured_at,likes\nV1,2026-12-01\n", "variant,captured_at,likes\n=1+1,2026-12-01,1\n",
                     "variant,captured_at,likes\n../x,2026-12-01,1\n", "variant,captured_at,likes\nV1,2026-12-01,99999999999\n"):
            self.assertFalse(m.parse_csv(text, resolver).ok, text)

    def test_a_variant_of_another_company_looks_missing(self):
        mine = lambda names: {n: KNOWN[n] for n in names if n == "V1"}  # noqa: E731
        result = m.parse_csv(GOOD, mine)
        self.assertEqual([e.line for e in result.errors], [3])
        self.assertEqual(result.errors[0].message, "This post was not found in your content.")

    def test_blank_lines_and_a_bom_are_tolerated(self):
        self.assertTrue(m.parse_csv("﻿" + GOOD + "\n,,,\n", resolver).ok)

    def test_the_key_is_stable_and_scoped_by_company(self):
        a = m.metric_key("A", "V1", T0, "csv")
        self.assertEqual(a, m.metric_key("A", "V1", T0, "csv"))
        self.assertNotEqual(a, m.metric_key("B", "V1", T0, "csv"))
        self.assertNotEqual(a, m.metric_key("A", "V1", T0, "api"))
        self.assertNotEqual(a, m.metric_key("A", "V1", T0 + timedelta(minutes=1), "csv"))


class FakeDb:
    def __init__(self):
        self.docs, self.queries = {}, []

    def exists(self, doctype, name):
        return name in self.docs


class FakeDoc:
    def __init__(self, store, values):
        self.store, self.values = store, values

    def __getattr__(self, key):
        if key in ("store", "values"):
            raise AttributeError(key)
        return self.values.get(key)

    def update(self, values):
        self.values.update(values)

    def save(self, **kw):
        self.store.docs[self.values["name"]] = self.values

    def insert(self, set_name=None, **kw):
        self.values["name"] = set_name
        self.store.docs[set_name] = self.values


def frappe_double(variants=None):
    db = FakeDb()
    fr = SimpleNamespace(db=db)

    def get_doc(arg, name=None):
        if isinstance(arg, dict):
            return FakeDoc(db, dict(arg))
        return FakeDoc(db, db.docs[name])

    def get_all(doctype, filters=None, **kw):
        db.queries.append((doctype, dict(filters or {})))
        if doctype == "Content Variant":
            return [SimpleNamespace(name=n, **v) for n, v in (variants or {}).items()
                    if v["company"] == filters["company"] and n in filters["name"][1]]
        return [SimpleNamespace(get=lambda k, d=None, r=r: r[k] if k in r else d, **r) for r in db.docs.values()
                if r["company"] == filters["company"] and (not filters.get("channel") or r["channel"] == filters["channel"])]

    fr.get_doc, fr.get_all = get_doc, get_all
    return fr


class StoreTests(unittest.TestCase):
    def store(self, company, fr):
        original = sys.modules.get("frappe")
        sys.modules["frappe"] = fr
        self.addCleanup(lambda: sys.modules.__setitem__("frappe", original) if original else sys.modules.pop("frappe", None))
        return m.FrappeMetricStore(company)

    def test_upsert_is_idempotent_on_variant_time_and_source(self):
        fr = frappe_double()
        store = self.store("A", fr)
        first = store.upsert([row("V1", likes=1, captured=T0, source="csv")])
        again = store.upsert([row("V1", likes=9, captured=T0, source="csv")])
        self.assertEqual((first, again), ({"created": 1, "updated": 0}, {"created": 0, "updated": 1}))
        self.assertEqual(len(fr.db.docs), 1)
        self.assertEqual(next(iter(fr.db.docs.values()))["likes"], 9)
        store.upsert([row("V1", likes=1, captured=T0, source="api")])           # another source is another row
        self.assertEqual(len(fr.db.docs), 2)

    def test_reads_and_variant_lookups_are_always_filtered_by_company(self):
        fr = frappe_double({"V1": {"company": "A", "channel": "facebook", "caption": "hi", "hashtags": "#a,#b", "scheduled_for": "2026-12-01 10:00:00"},
                            "V9": {"company": "B", "channel": "x", "caption": "other", "hashtags": "", "scheduled_for": None}})
        a, b = self.store("A", fr), self.store("B", fr)
        a.upsert([row("V1", likes=1)])
        self.assertEqual(len(a.read()), 1)
        self.assertEqual(b.read(), [])                                       # company B sees nothing of A
        self.assertEqual(set(a.resolve_variants(["V1", "V9"])), {"V1"})      # V9 belongs to B: looks missing
        self.assertEqual(a.resolve_variants(["V1"])["V1"]["hashtags"], ["a", "b"])
        self.assertTrue(all(q[1].get("company") in ("A", "B") for q in fr.db.queries))

    def test_csv_import_of_another_companys_variant_is_refused(self):
        fr = frappe_double({"V9": {"company": "B", "channel": "x", "caption": "other", "hashtags": "", "scheduled_for": None}})
        a = self.store("A", fr)
        result = m.parse_csv("variant,captured_at,likes\nV9,2026-12-01,5\n", a.resolve_variants)
        self.assertFalse(result.ok)
        self.assertEqual(fr.db.docs, {})

    def test_a_missing_variant_doctype_means_nothing_matches(self):
        fr = frappe_double()
        fr.get_all = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no table"))
        self.assertEqual(self.store("A", fr).resolve_variants(["V1"]), {})


if __name__ == "__main__":
    unittest.main()
