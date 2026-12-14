"""Help Center search (lexical, English and Bangla), routes and article rules (CA4). Pure: no Frappe."""
import unittest
from datetime import datetime

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.conversations.helpcenter import articles as A
from reckon_sales_agent.conversations.helpcenter import portals as P
from reckon_sales_agent.conversations.helpcenter import search as S

NOW = datetime(2026, 12, 14, 10, 0)
AGENT = {"Reckon Sales Agent User"}
MANAGER = {"Reckon Sales Agent Manager"}


def doc(i, title, summary="", body=""):
    return {"id": i, "tokens": {"title": S.normalise(title), "summary": S.normalise(summary), "body": S.normalise(body)}}


class Normalise(unittest.TestCase):
    def test_case_and_bengali_digits(self):
        self.assertEqual(S.normalise("Refund ১২৩"), ["refund", "123"])

    def test_bangla_words_stay_whole(self):
        self.assertEqual(S.normalise("টাকা ফেরত পলিসি"), ["টাকা", "ফেরত", "পলিসি"])

    def test_nfc_equivalence(self):
        self.assertEqual(S.normalise("é"), S.normalise("é"))

    def test_query_terms_drop_stop_words_and_dupes(self):
        self.assertEqual(S.query_terms("How do I get a refund refund?"), ["refund"])

    def test_query_is_capped(self):
        self.assertLessEqual(len(S.query_terms(" ".join(f"word{i}" for i in range(50)))), S.MAX_TERMS + 4)

    def test_synonyms_both_ways(self):
        syn = S.parse_synonyms("refund, return, reimbursement\nডেলিভারি = শিপিং")
        self.assertIn("return", S.query_terms("refund", syn))
        self.assertIn("refund", S.query_terms("return", syn))
        self.assertIn("শিপিং", S.query_terms("ডেলিভারি", syn))

    def test_synonyms_ignore_phrases_and_junk(self):
        self.assertEqual(S.parse_synonyms("money back, refund"), {})
        self.assertEqual(S.parse_synonyms(None), {})


class Ranking(unittest.TestCase):
    def test_title_beats_body(self):
        docs = [doc(1, "Shipping", body="refund is not covered for shipping"), doc(2, "Refund policy", "How refunds work")]
        ranked = S.rank_articles(S.query_terms("refund"), docs)
        self.assertEqual(ranked[0][0]["id"], 2)

    def test_no_match_scores_nothing(self):
        self.assertEqual(S.rank_articles(S.query_terms("zebra"), [doc(1, "Refund policy")]), [])

    def test_prefix_match_counts_but_less(self):
        full = S.score(["refund"], doc(1, "refund")["tokens"])
        prefix = S.score(["refund"], doc(1, "refunds")["tokens"])
        self.assertGreater(full, prefix)
        self.assertGreater(prefix, 0)

    def test_bangla_ranking(self):
        docs = [doc(1, "ডেলিভারি সময়", body="ঢাকায় দুই দিন"), doc(2, "টাকা ফেরত নীতি", "কীভাবে টাকা ফেরত পাবেন")]
        self.assertEqual(S.rank_articles(S.query_terms("টাকা ফেরত"), docs)[0][0]["id"], 2)

    def test_limit_and_stable_order(self):
        docs = [doc(i, f"Refund {i}") for i in range(30)]
        ranked = S.rank_articles(S.query_terms("refund"), docs, 5)
        self.assertEqual(len(ranked), 5)
        self.assertEqual([d["id"] for d, _ in ranked], sorted(d["id"] for d, _ in ranked))


class Routes(unittest.TestCase):
    def test_known_routes(self):
        self.assertEqual(P.parse_route("").kind, "home")
        self.assertEqual(P.parse_route("bn").locale, "bn")
        r = P.parse_route("/bn/a/my-slug")
        self.assertEqual((r.kind, r.locale, r.slug), ("article", "bn", "my-slug"))
        self.assertEqual(P.parse_route("c/shipping").kind, "category")
        self.assertEqual(P.parse_route("search").kind, "search")
        self.assertEqual(P.parse_route("sitemap.xml").kind, "sitemap")
        self.assertEqual(P.parse_route("robots.txt").kind, "robots")

    def test_bad_routes_are_not_found(self):
        for rest in ("fr", "a/../x", "a/x/y", "a", "c", "x/y/z/w/v", "a/<script>", "a/x;y", "a/x?y", "..", "a/" + "x" * 300):
            self.assertEqual(P.parse_route(rest).kind, "notfound", rest)

    def test_locale_must_be_offered(self):
        self.assertEqual(P.parse_route("bn/a/x", ("en",)).kind, "notfound")

    def test_bangla_slug_is_a_valid_segment(self):
        self.assertEqual(P.parse_route("bn/a/রিটার্ন-পলিসি").kind, "article")

    def test_portal_slug_rules(self):
        self.assertTrue(P.valid_portal_slug("acme-help"))
        for bad in ("api", "app", "A", "a", "ab", "-x-", "a--b", "x" * 80, "help", "method", "bn", ""):
            self.assertFalse(P.valid_portal_slug(bad), bad)

    def test_portal_resolution_never_trusts_other_hosts(self):
        ref = P.PortalRef if hasattr(P, "PortalRef") else None
        calls = []

        def lookup(kind, value):
            calls.append((kind, value))
            return None

        self.assertIsNone(P.resolve_portal_with(lookup, "evil.example", "/help/api"))
        self.assertIsNone(P.resolve_portal_with(lookup, "x.example", "/other/acme"))
        del ref


class Slugs(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(A.slugify("Hello, World!", set()), "hello-world")
        self.assertEqual(A.slugify("Hello, World!", {"hello-world"}), "hello-world-2")
        self.assertEqual(A.slugify("রিটার্ন পলিসি", set()), "রিটার্ন-পলিসি")
        self.assertTrue(A.valid_slug(A.slugify("???", set())))
        self.assertLessEqual(len(A.slugify("x " * 200, set())), A.MAX_SLUG + 4)

    def test_valid_slug(self):
        for ok in ("ok-slug", "রিটার্ন", "a1"):
            self.assertTrue(A.valid_slug(ok), ok)
        for bad in ("a--b", "-a", "a-", "A B", "a/b", "a%20b", "", "x" * 200, "../a"):
            self.assertFalse(A.valid_slug(bad), bad)


class SaveRules(unittest.TestCase):
    def clean(self, **kw):
        return A.clean_article_data({"title": "Refunds", "body_markdown": "text", **kw})

    def test_clean_rejects_bad_input(self):
        for data in ({"title": ""}, {"title": "x", "locale": "fr"}, {"title": "x", "slug": "A B"}, {"title": "x" * 300},
                     {"title": "x", "body_markdown": "y" * 200_000}, {"title": "x", "translation_group": "a b"}):
            with self.assertRaises(ValidationFailed, msg=str(data)[:40]):
                A.clean_article_data(data)

    def test_clean_never_takes_status_author_or_html(self):
        out = self.clean(status="Published", author="x@y.z", body_html="<script>", view_count=99, company="other")
        for key in ("status", "author", "body_html", "view_count", "company"):
            self.assertNotIn(key, out)

    def test_agent_creates_a_draft_they_own(self):
        plan = A.plan_save(None, self.clean(), set(), "a@x.com", AGENT, NOW)
        self.assertEqual((plan.fields["status"], plan.fields["author"], plan.fields["version"]), ("Draft", "a@x.com", 1))

    def test_a_viewer_cannot_write(self):
        with self.assertRaises(PermissionDenied):
            A.plan_save(None, self.clean(), set(), "v@x.com", {"Guest"}, NOW)

    def test_agent_edits_only_own_unpublished(self):
        mine = {"author": "a@x.com", "status": "Draft", "slug": "s", "title": "T", "version": 1}
        self.assertEqual(A.plan_save(mine, self.clean(), set(), "a@x.com", AGENT, NOW).fields["version"], 2)
        for other in ({**mine, "author": "b@x.com"}, {**mine, "status": "Published"}, {**mine, "status": "Archived"}):
            with self.assertRaises(PermissionDenied):
                A.plan_save(other, self.clean(), set(), "a@x.com", AGENT, NOW)
        self.assertEqual(A.plan_save({**mine, "status": "Published"}, self.clean(), set(), "m@x.com", MANAGER, NOW).fields["version"], 2)

    def test_slug_conflict_is_refused(self):
        with self.assertRaises(ValidationFailed):
            A.plan_save(None, self.clean(slug="taken"), {"Taken"}, "a@x.com", AGENT, NOW)

    def test_changing_a_published_slug_keeps_the_old_one_for_a_redirect(self):
        pub = {"author": "a@x.com", "status": "Published", "slug": "old", "title": "T", "version": 3, "slug_history_json": "[]"}
        plan = A.plan_save(pub, self.clean(slug="new"), set(), "m@x.com", MANAGER, NOW)
        self.assertTrue(plan.slug_changed)
        self.assertIn("old", plan.fields["slug_history_json"])

    def test_drafts_do_not_keep_history(self):
        draft = {"author": "a@x.com", "status": "Draft", "slug": "old", "title": "T", "version": 1}
        plan = A.plan_save(draft, self.clean(slug="new"), set(), "a@x.com", AGENT, NOW)
        self.assertNotIn("slug_history_json", plan.fields)

    def test_status_moves(self):
        self.assertEqual(A.plan_status("publish", "Draft", MANAGER, True, True), "Published")
        self.assertEqual(A.plan_status("unpublish", "Published", MANAGER, True, True), "Draft")
        self.assertEqual(A.plan_status("submit", "Draft", AGENT, True, True), "In review")
        with self.assertRaises(PermissionDenied):
            A.plan_status("publish", "Draft", AGENT, True, True)
        with self.assertRaises(ValidationFailed):
            A.plan_status("publish", "Draft", MANAGER, True, False)
        with self.assertRaises(ValidationFailed):
            A.plan_status("unpublish", "Draft", MANAGER, True, True)
        with self.assertRaises(ValidationFailed):
            A.plan_status("delete", "Draft", MANAGER, True, True)

    def test_derived_fields_are_sanitised(self):
        out = A.derived_fields("# Hi\n\n<script>alert(1)</script> [x](javascript:alert(1))", set())
        self.assertNotIn("<script", out["body_html"])
        self.assertNotIn("javascript:", out["body_html"])
        self.assertIn("Hi", out["body_text"])

    def test_image_hosts_of(self):
        self.assertEqual(A.image_hosts_of("https://cdn.example.com/x\nbad host\nlocalhost\nIMG.example.org"),
                         {"cdn.example.com", "img.example.org"})


if __name__ == "__main__":
    unittest.main()
