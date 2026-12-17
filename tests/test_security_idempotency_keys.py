"""F-6: keys written to the site-wide unique ``idempotency_key`` fields must carry the Company when they come from
something two companies can share (an inbound email's Message-ID, a provider id)."""
import re
import unittest

from s6_support import APP

from reckon_sales_agent.idempotency import MAX_LENGTH, scoped_key


class ScopedKeyTests(unittest.TestCase):
    def test_two_companies_never_share_a_key_for_the_same_external_id(self):
        self.assertNotEqual(scoped_key("Acme", "received", "<m1@mail>"), scoped_key("Beta", "received", "<m1@mail>"))

    def test_the_company_survives_cutting_to_the_field_length(self):
        key = scoped_key("Acme", "answer", "x" * 500)
        self.assertEqual(len(key), MAX_LENGTH)
        self.assertTrue(key.startswith("Acme:"))

    def test_a_key_without_a_company_is_refused(self):
        for bad in ("", None, "  "):
            with self.assertRaises(ValueError):
                scoped_key(bad, "x")


class WritersUseScopedKeysTests(unittest.TestCase):
    def source(self, name):
        return (APP / name).read_text(encoding="utf-8")

    def test_inbound_reply_events_and_answers_are_keyed_by_company(self):
        engine = self.source("campaigns/engine.py")
        self.assertIn('scoped_key(message.company, "received", source_key)', engine)
        self.assertNotRegex(engine, r'f"received:\{source_key\}"')
        self.assertIn('scoped_key(message.company, "answer", source_key)', self.source("agents/engagement_agent.py"))

    def test_no_writer_builds_a_key_from_a_bare_external_id(self):
        bare = re.compile(r'"idempotency_key":\s*f"(?:received|answer|inbound|reply):\{(?!company|message\.company)')
        bad = [str(p.relative_to(APP)) for p in APP.rglob("*.py") if bare.search(p.read_text(encoding="utf-8", errors="ignore"))]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
