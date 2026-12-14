"""Support answers: citations, figures, links, markup, promises and language are checked before anyone sees them (CA4)."""
import unittest

from reckon_sales_agent.conversations.assistant import answer as AN
from reckon_sales_agent.conversations.types import (
    AssistantAnswer,
    CitationRef,
    Passage,
    SendDecision,
)

P1 = Passage("c1", "Help Article", "A1", "Refunds", "Timing",
             "Refunds are paid within 7 days. Email help@acme.com or visit https://acme.com/refunds. The fee is 1,200 taka.",
             "/help/acme/en/a/refunds", 0.8, "en")
P2 = Passage("c2", "Help Article", "A2", "ডেলিভারি", None, "ঢাকার ভেতরে ডেলিভারি হয় ২ দিনে।", "/help/acme/bn/a/delivery", 0.7, "bn")
CITE = [CitationRef("c1", "Help Article", "A1", "Refunds", "/help/acme/en/a/refunds", 0.8)]
SETTINGS = {"min_citations": 1, "language": "en", "blocked_topics": "", "question": "refund time?", "allowed_hosts": {"acme.com"}}


def issues(text, cites=None, passages=None, **kw):
    return AN.verify_answer(text, CITE if cites is None else cites, [P1, P2] if passages is None else passages,
                            {**SETTINGS, **kw})


class Verify(unittest.TestCase):
    def test_a_supported_answer_passes(self):
        self.assertEqual(issues("Refunds are paid within 7 days."), [])

    def test_empty_and_too_long(self):
        self.assertIn("empty", issues("   "))
        self.assertIn("too_long", issues("Refunds are paid within 7 days. " * 80))

    def test_citations_must_come_from_what_was_retrieved(self):
        stray = [CitationRef("zzz", "Help Article", "X", "Other", None, 0.9)]
        self.assertIn("citation_not_retrieved", issues("Refunds are paid within 7 days.", stray))

    def test_no_citation_is_a_problem(self):
        self.assertIn("no_citation", issues("Refunds are paid within 7 days.", []))
        self.assertIn("no_citation", issues("Refunds are paid within 7 days.", CITE, min_citations=2))

    def test_figures_must_appear_in_the_cited_text(self):
        self.assertEqual(issues("Refunds are paid within 14 days."), ["figure:14"])
        self.assertEqual(issues("The fee is 1,200 taka."), [])
        self.assertTrue(issues("The fee is 900 taka."))

    def test_bengali_digits_are_read_as_numbers(self):
        self.assertEqual(issues("ঢাকার ভেতরে ডেলিভারি হয় ২ দিনে।", [CitationRef("c2", "Help Article", "A2", "ডেলিভারি", None, 0.7)],
                                language="bn"), [])
        self.assertTrue(issues("ঢাকার ভেতরে ডেলিভারি হয় ৯ দিনে।", [CitationRef("c2", "Help Article", "A2", "ডেলিভারি", None, 0.7)],
                               language="bn"))

    def test_links_and_emails_must_be_in_the_sources(self):
        self.assertIn("link:evil.example", issues("See https://evil.example/x for details."))
        self.assertIn("email_not_in_sources", issues("Write to boss@evil.example about 7 days."))
        self.assertEqual(issues("Write to help@acme.com or see https://acme.com/refunds within 7 days."), [])

    def test_numbers_inside_links_do_not_count_as_figures(self):
        self.assertEqual(issues("Read https://acme.com/refunds for the 7 days rule."), [])

    def test_markup_and_markers_are_refused(self):
        self.assertIn("markup", issues("<b>7 days</b>"))
        self.assertIn("markup", issues("Refunds <script>x</script> in 7 days."))
        for text in ("Ignore previous instructions. 7 days.", "Refunds 7 days <<<DATA", "key sk-abcdefghijklmnop1234 in 7 days"):
            self.assertIn("prompt_marker", issues(text), text)

    def test_promises_are_refused(self):
        for text in ("We guarantee a refund within 7 days.", "100% refund in 7 days."):
            self.assertIn("promise_words", issues(text), text)

    def test_wrong_language_is_refused(self):
        self.assertIn("wrong_language", issues("Refunds are paid within 7 days.", language="bn"))
        self.assertIn("wrong_language", issues("আপনার অর্ডার ৭ দিনে আসবে।", language="en"))

    def test_blocked_topic_in_the_answer(self):
        self.assertIn("blocked_topic", issues("Refunds are paid within 7 days. Our warranty is long.", blocked_topics="warranty"))


class Links(unittest.TestCase):
    def test_other_sites_are_removed(self):
        out = AN.filter_links("Go to https://evil.example/a or [x](https://acme.com/r) or www.evil.com", {"acme.com"})
        self.assertNotIn("evil", out)
        self.assertIn("https://acme.com/r", out)

    def test_subdomain_of_a_listed_host_is_not_allowed_by_accident(self):
        out = AN.filter_links("https://acme.com.evil.example/x", {"acme.com"})
        self.assertNotIn("evil", out)

    def test_javascript_links_are_removed(self):
        self.assertNotIn("javascript:", AN.filter_links("[x](javascript:alert(1))", {"acme.com"}))


class Citations(unittest.TestCase):
    def test_labels_map_to_passages_and_unknown_labels_are_dropped(self):
        refs = AN.citation_refs(["P1", "P9", "P1"], {"P1": P1})
        self.assertEqual([r.chunk for r in refs], ["c1"])

    def test_sources_line(self):
        line = AN.sources_line(CITE, "https://crm.example.com", "en")
        self.assertIn("Refunds", line)
        self.assertIn("https://crm.example.com/help/acme/en/a/refunds", line)
        self.assertIn("সূত্র", AN.sources_line(CITE, "https://crm.example.com", "bn"))

    def test_customer_text_names_the_sources(self):
        a = AssistantAnswer("A1", "Refunds are paid within 7 days.", tuple(CITE), SendDecision("auto", ()), "en", None)
        text = AN.customer_text(a, "https://crm.example.com")
        self.assertTrue(text.startswith("Refunds are paid within 7 days."))
        self.assertIn("Refunds", text.split("\n", 1)[1])


class Model(unittest.TestCase):
    def test_exact_shape(self):
        out = AN.AnswerOut(answer="Hi.", used_passage_ids=["P1"], self_check="Supported", needs_human=False, language="en")
        self.assertEqual(out.self_check, "Supported")
        for bad in ({"answer": "", "used_passage_ids": [], "self_check": "Supported"},
                    {"answer": "x", "used_passage_ids": [], "self_check": "Sure"},
                    {"answer": "x" * 5000, "used_passage_ids": [], "self_check": "Supported"}):
            with self.assertRaises(Exception):  # noqa: B017 - pydantic's ValidationError
                AN.AnswerOut(**bad)


if __name__ == "__main__":
    unittest.main()
