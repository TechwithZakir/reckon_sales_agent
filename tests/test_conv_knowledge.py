"""Support assistant knowledge: chunking, document checks and text extraction (CA4). Pure: no Frappe."""
import io
import unittest
import zipfile

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations.assistant import knowledge as K
from reckon_sales_agent.conversations.assistant import retrieve as R


class Chunking(unittest.TestCase):
    def test_long_text_is_split_with_overlap(self):
        words = [f"w{i}" for i in range(500)]
        chunks = K.chunk_text(" ".join(words), "H", max_words=200, overlap=20)
        self.assertEqual(len(chunks), 3)
        self.assertTrue(all(len(c.split()) <= 200 for c in chunks))
        self.assertEqual(chunks[0].split()[-20:], chunks[1].split()[:20])

    def test_short_text_is_one_chunk(self):
        self.assertEqual(K.chunk_text("A short answer.", None), ["A short answer."])

    def test_empty_text_is_nothing(self):
        self.assertEqual(K.chunk_text("   \n  ", "H"), [])

    def test_a_chunk_never_exceeds_the_size_cap(self):
        for chunk in K.chunk_text("x" * 5000, None):
            self.assertLessEqual(len(chunk), K.MAX_CHUNK_CHARS)

    def test_sections_follow_headings(self):
        self.assertEqual(K.plain_sections("# A\nbody a\n\n## B\nbody b"), [("A", "body a"), ("B", "body b")])

    def test_faq_is_a_question_and_answer(self):
        sections = K.faq_sections("When do you open?", "At 10 am.")
        self.assertEqual(len(sections), 1)
        self.assertIn("At 10 am.", sections[0][1])

    def test_build_chunks_have_stable_hashes_and_positions(self):
        a = K.build_chunks([("H", "some text here"), ("I", "other text")], "Help Article", "A1", "T", "/u", "en")
        b = K.build_chunks([("H", "some text here"), ("I", "other text")], "Help Article", "A1", "T", "/u", "en")
        self.assertEqual([c["content_hash"] for c in a], [c["content_hash"] for c in b])
        self.assertEqual([c["position"] for c in a], [0, 1])
        self.assertNotEqual(a[0]["content_hash"], a[1]["content_hash"])
        self.assertEqual(a[0]["ref_name"], "A1")

    def test_language_is_detected_when_not_given(self):
        rows = K.build_chunks([(None, "আপনার অর্ডার কালকে পৌঁছাবে এবং আপনি খবর পাবেন")], "X", "1", "T", None, None)
        self.assertEqual(rows[0]["language"], "bn")


class Documents(unittest.TestCase):
    def test_allowed_types_and_limits(self):
        for name in ("a.pdf", "a.docx", "a.txt", "a.md", "a.html", "A.PDF"):
            self.assertTrue(K.validate_document(name, 100).startswith("."))
        for name, size in (("a.exe", 10), ("a", 10), ("a.pdf", 0), ("a.pdf", K.MAX_DOCUMENT_BYTES + 1), ("a.pdf.exe", 10), ("a.svg", 10)):
            with self.assertRaises(ValidationFailed, msg=name):
                K.validate_document(name, size)

    def test_text_and_markdown(self):
        text = K.extract_text("a.txt", b"Returns are accepted for seven days after delivery.")
        self.assertIn("seven days", text)

    def test_bangla_text_file(self):
        text = K.extract_text("a.txt", "রিটার্ন পলিসি: সাত দিনের মধ্যে ফেরত নেওয়া হয়।".encode())
        self.assertIn("রিটার্ন", text)

    def test_html_drops_scripts_and_markup(self):
        text = K.extract_text("a.html", b"<h1>Title</h1><script>steal()</script><p>Hello there, this text is long enough.</p>")
        self.assertIn("Hello there", text)
        self.assertNotIn("steal", text)
        self.assertNotIn("<", text)

    def test_docx(self):
        body = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                "<w:p><w:r><w:t>Warranty lasts twelve months from purchase.</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>Keep the receipt.</w:t></w:r></w:p></w:body></w:document>")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", body)
        text = K.extract_text("a.docx", buf.getvalue())
        self.assertIn("Warranty lasts twelve months", text)
        self.assertIn("Keep the receipt", text)

    def test_broken_documents_give_a_plain_error(self):
        for name, data in (("a.docx", b"not a zip file at all"), ("a.pdf", b"%PDF-broken"), ("a.txt", b"   "), ("a.txt", b"short")):
            with self.assertRaises(ValidationFailed, msg=name):
                K.extract_text(name, data)

    def test_zip_bomb_is_refused(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/document.xml", "<w:t>" + "a" * 60_000_000 + "</w:t>")
        with self.assertRaises(ValidationFailed):
            K.extract_text("a.docx", buf.getvalue())


class Retrieval(unittest.TestCase):
    CHUNKS = [
        {"name": "c1", "title": "Refund policy", "heading": "Timing", "text": "Refunds are paid within 7 days.", "language": "en"},
        {"name": "c2", "title": "Delivery", "heading": None, "text": "Delivery takes 2 days in Dhaka.", "language": "en"},
        {"name": "c3", "title": "ডেলিভারি", "heading": None, "text": "ঢাকায় ডেলিভারি ২ দিনে হয়।", "language": "bn"},
        {"name": "c4", "title": "Hours", "heading": None, "text": "Open Saturday to Thursday.", "language": "en"},
    ]

    def ranked(self, query, k=3):
        from reckon_sales_agent.conversations.helpcenter.search import query_terms

        return R.rank(query_terms(query), [dict(c) for c in self.CHUNKS], k)

    def test_best_chunk_first_and_scores_are_in_range(self):
        out = self.ranked("refund timing")
        self.assertEqual(out[0][0]["name"], "c1")
        self.assertTrue(all(0 < score <= 1 for _c, score in out))

    def test_no_overlap_means_no_result(self):
        self.assertEqual(self.ranked("zebra giraffe"), [])
        self.assertEqual(R.rank([], [dict(c) for c in self.CHUNKS], 3), [])

    def test_title_words_count_extra(self):
        out = self.ranked("hours")
        self.assertEqual(out[0][0]["name"], "c4")

    def test_a_word_start_matches_the_longer_word_at_half_weight(self):
        self.assertEqual(R._matches("refunds", ["refunds"]), 1.0)
        self.assertEqual(R._matches("refun", ["refunds"]), 0.5)
        self.assertEqual(R._matches("re", ["refunds"]), 0.0)          # two letters: exact words only
        self.assertEqual(R._matches("refun", ["refundable-and-more"]), 0.0)   # a long tail is not a variant
        self.assertTrue(self.ranked("refun"))

    def test_bangla_query_finds_bangla_chunk(self):
        self.assertEqual(self.ranked("ডেলিভারি")[0][0]["name"], "c3")

    def test_language_preference_keeps_other_language_as_fallback(self):
        scored = self.ranked("delivery ডেলিভারি", 4)
        bn = R.prefer_language(scored, "bn", 2)
        self.assertEqual(bn[0][0]["language"], "bn")
        self.assertEqual(len(bn), 2)

    def test_to_passage(self):
        p = R.to_passage({**self.CHUNKS[0], "ref_doctype": "Help Article", "ref_name": "A1", "url": "/u"}, 0.5)
        self.assertEqual((p.chunk, p.ref_name, p.score, p.language), ("c1", "A1", 0.5, "en"))

    def test_stable_order_for_equal_scores(self):
        chunks = [{"name": f"c{i}", "title": "t", "text": "same words here", "position": i} for i in range(5)]
        out = R.rank(["same"], chunks, 5)
        self.assertEqual([c["name"] for c, _ in out], [f"c{i}" for i in range(5)])


if __name__ == "__main__":
    unittest.main()
