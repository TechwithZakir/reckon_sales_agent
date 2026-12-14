"""Enrichment: merge, staleness, planner, email checks, extractors, SSRF reuse (no bench needed)."""
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.enrichment.contract import FieldValue, utcnow  # noqa: E402
from reckon_sales_agent.enrichment.email_check import check_email  # noqa: E402
from reckon_sales_agent.enrichment.extractors import (  # noqa: E402
    contact_pages,
    jsonld_business,
    mailto_links,
    sitemap_urls,
    tel_links,
)
from reckon_sales_agent.enrichment.merge import merge_all, merge_field, staleness  # noqa: E402
from reckon_sales_agent.enrichment.planner import paid_step, plan_steps  # noqa: E402
from reckon_sales_agent.providers.enrichment import FakeEnrichmentProvider  # noqa: E402

NOW = utcnow()


def fv(field, value, source, days=0, **kw):
    return FieldValue(field, value, source, observed_at=NOW - timedelta(days=days), **kw)


class MergeTests(unittest.TestCase):
    def test_source_order_places_beats_jsonld_beats_snippet(self):
        r = merge_field("phone", [fv("phone", "+8801711000001", "search_snippet"),
                                  fv("phone", "+8801711000002", "onsite_jsonld"),
                                  fv("phone", "+8801711000003", "places_api")], NOW)
        self.assertEqual(r.best.value, "+8801711000003")
        self.assertTrue(r.conflict)
        self.assertEqual(r.runner_up.value, "+8801711000002")

    def test_corroboration_raises_and_conflict_lowers(self):
        solo = merge_field("email", [fv("email", "a@acme.com", "onsite_contact_link")], NOW)
        agree = merge_field("email", [fv("email", "a@acme.com", "onsite_contact_link"),
                                      fv("email", "A@ACME.com", "directory")], NOW)
        clash = merge_field("email", [fv("email", "a@acme.com", "onsite_contact_link"),
                                      fv("email", "b@acme.com", "directory")], NOW)
        self.assertGreater(agree.confidence, solo.confidence)
        self.assertLess(clash.confidence, solo.confidence)
        self.assertEqual(agree.corroborated_by, ["directory"])
        self.assertFalse(agree.conflict)

    def test_same_source_repeating_is_not_corroboration(self):
        one = merge_field("email", [fv("email", "a@x.com", "directory")], NOW)
        twice = merge_field("email", [fv("email", "a@x.com", "directory"), fv("email", "a@x.com", "directory")], NOW)
        self.assertEqual(one.confidence, twice.confidence)

    def test_phone_formats_agree(self):
        r = merge_field("phone", [fv("phone", "01711-000001", "onsite_text"),
                                  fv("phone", "+880 1711 000001", "directory")], NOW)
        self.assertFalse(r.conflict)

    def test_staleness_decays_and_can_flip_winner(self):
        self.assertAlmostEqual(staleness("phone", NOW, NOW), 1.0)
        self.assertAlmostEqual(staleness("phone", NOW - timedelta(days=365), NOW), 0.5, places=2)
        self.assertGreaterEqual(staleness("phone", NOW - timedelta(days=9000), NOW), 0.2)
        r = merge_field("address", [fv("address", "Old Rd 1", "places_api", days=1500),
                                    fv("address", "New Rd 2", "onsite_jsonld", days=5)], NOW)
        self.assertEqual(r.best.value, "New Rd 2")

    def test_verified_and_failed(self):
        good = merge_field("email", [fv("email", "a@x.com", "directory", verified="verified")], NOW)
        bad = merge_field("email", [fv("email", "a@x.com", "directory", verified="failed")], NOW)
        self.assertGreater(good.confidence, bad.confidence)

    def test_empty_and_merge_all(self):
        self.assertIsNone(merge_field("phone", [], NOW).best)
        out = merge_all([fv("phone", "01711000001", "places_api"), fv("email", "a@x.com", "directory")], NOW)
        self.assertEqual(set(out), {"phone", "email"})

    def test_contract_validation(self):
        with self.assertRaises(ValueError):
            FieldValue("fax", "1", "places_api")
        with self.assertRaises(ValueError):
            FieldValue("phone", "1", "rumour")
        with self.assertRaises(ValueError):
            FieldValue("phone", "1", "places_api", confidence=1.5)


class PlannerTests(unittest.TestCase):
    def test_cheapest_first_and_budget(self):
        plan = plan_steps(present={"website"}, done=set(), budget=100, has_website=True)
        costs = [s.cost for s in plan.steps]
        self.assertEqual(costs, sorted(costs))
        small = plan_steps(present={"website"}, done=set(), budget=2, has_website=True)
        self.assertLessEqual(small.spent, 2)
        self.assertTrue(small.skipped_for_budget)

    def test_nothing_missing_nothing_planned(self):
        from reckon_sales_agent.enrichment.planner import CORE_FIELDS
        self.assertEqual(plan_steps(present=set(CORE_FIELDS), done=set(), budget=50, has_website=True).steps, ())

    def test_no_website_means_no_site_steps(self):
        self.assertEqual(plan_steps(present=set(), done=set(), budget=50, has_website=False).steps, ())

    def test_done_steps_skipped(self):
        plan = plan_steps(present=set(), done={"own_site_home"}, budget=50, has_website=True)
        self.assertNotIn("own_site_home", [s.key for s in plan.steps])

    def test_paid_only_when_allowed_and_after_free(self):
        provider = FakeEnrichmentProvider(cost_units=5)
        steps = [paid_step(provider)]
        free = plan_steps(present=set(), done=set(), budget=50, has_website=False, paid_providers=steps)
        self.assertFalse(any(s.paid for s in free.steps))
        paid = plan_steps(present=set(), done=set(), budget=50, has_website=True, paid_providers=steps,
                          allow_paid=True)
        keys = [s.key for s in paid.steps]
        self.assertTrue(keys[-1].startswith("provider:") or any(s.paid for s in paid.steps))
        self.assertEqual([s.paid for s in paid.steps], sorted(s.paid for s in paid.steps))
        poor = plan_steps(present=set(), done=set(), budget=3, has_website=True, paid_providers=steps,
                          allow_paid=True)
        self.assertFalse(any(s.paid for s in poor.steps))
        self.assertEqual(provider.calls, [])  # planning never calls a provider

    def test_fake_provider_records_company(self):
        p = FakeEnrichmentProvider({"acme.com": {"email": "ceo@acme.com"}})
        got = p.lookup(company="Co A", business_name="Acme", domain="acme.com", fields=("email", "phone"))
        self.assertEqual([g.value for g in got], ["ceo@acme.com"])
        self.assertEqual(p.calls[0]["company"], "Co A")


class EmailTests(unittest.TestCase):
    def test_classes(self):
        ok = lambda d: ["mx.example.net"]  # noqa: E731
        self.assertEqual(check_email("jane@acme.com", ok).deliverability, "deliverable")
        self.assertEqual(check_email("jane@acme.com", ok).verified_status, "verified")
        role = check_email("Sales@acme.com", ok)
        self.assertTrue(role.is_role)
        self.assertEqual(role.deliverability, "risky")
        self.assertEqual(check_email("info+x@acme.com", ok).deliverability, "risky")
        self.assertEqual(check_email("a@mailinator.com", ok).deliverability, "undeliverable")
        self.assertTrue(check_email("a@x.mailinator.com", ok).is_disposable)
        self.assertEqual(check_email("jane@gmail.com", ok).deliverability, "risky")
        self.assertEqual(check_email("not-an-email", ok).deliverability, "undeliverable")
        self.assertEqual(check_email("a..b@acme.com", ok).deliverability, "undeliverable")

    def test_mx_outcomes(self):
        def nx(d):
            raise LookupError(d)

        def slow(d):
            raise TimeoutError()
        self.assertEqual(check_email("a@gone.com", nx).deliverability, "undeliverable")
        self.assertEqual(check_email("a@gone.com", lambda d: ["."]).mx, "none")  # null MX
        self.assertEqual(check_email("a@acme.com", slow).deliverability, "unknown")
        self.assertEqual(check_email("a@acme.com").mx, "skipped")
        self.assertEqual(check_email("a@acme.com").deliverability, "unknown")


HTML = """<html><head><script type="application/ld+json">
{"@context":"https://schema.org","@graph":[{"@type":"LocalBusiness","name":"Acme Foods","telephone":"01711-000001",
"email":"mailto:sales@acme.com","url":"https://acme.com","additionalType":"Food wholesaler",
"address":{"@type":"PostalAddress","streetAddress":"1 Mill Rd","addressLocality":"Dhaka","addressCountry":"BD"},
"sameAs":["https://facebook.com/acme"],"employee":{"@type":"Person","name":"Rahim Uddin","jobTitle":"Head of Sales"}},
{"@type":"Person","name":"Karim","jobTitle":"MD"}]}</script>
<script type="application/ld+json">{broken</script></head><body>
<a href="tel:+8801711000001">call</a><a href="TEL:01811-222333?x=1">c2</a><a href="mailto:Sales@Acme.com?subject=Hi">m</a>
</body></html>"""


class ExtractorTests(unittest.TestCase):
    def test_jsonld(self):
        b = jsonld_business(HTML)
        self.assertEqual(b["name"], "Acme Foods")
        self.assertEqual(b["email"], "sales@acme.com")
        self.assertIn("Dhaka", b["address"])
        self.assertEqual(b["social_links"], ["https://facebook.com/acme"])
        self.assertIn({"name": "Rahim Uddin", "title": "Head of Sales"}, b["people"])
        self.assertIn({"name": "Karim", "title": "MD"}, b["people"])

    def test_tel_and_mailto(self):
        self.assertEqual(tel_links(HTML), ["+8801711000001", "+8801811222333"])
        self.assertEqual(mailto_links(HTML), ["sales@acme.com"])
        self.assertEqual(tel_links(""), [])

    def test_sitemap(self):
        xml = ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://acme.com/contact</loc></url>'
               '<url><loc>https://evil.test/x</loc></url><url><loc>javascript:alert(1)</loc></url>'
               '<url><loc>https://acme.com/team</loc></url><url><loc>https://acme.com/blog</loc></url></urlset>')
        urls = sitemap_urls(xml, "https://acme.com/sitemap.xml")
        self.assertEqual(urls, ["https://acme.com/contact", "https://acme.com/team", "https://acme.com/blog"])
        self.assertEqual(contact_pages(urls), ["https://acme.com/contact", "https://acme.com/team"])
        self.assertEqual(len(sitemap_urls(xml, "https://acme.com/", limit=1)), 1)

    def test_sitemap_refuses_entities_and_garbage(self):
        bomb = '<!DOCTYPE x [<!ENTITY a "aaa">]><urlset><url><loc>https://acme.com/&a;</loc></url></urlset>'
        self.assertEqual(sitemap_urls(bomb, "https://acme.com"), [])
        self.assertEqual(sitemap_urls("<not xml", "https://acme.com"), [])


class SsrfTests(unittest.TestCase):
    """Any enrichment fetch goes through research.url_safety.fetch; internal targets must be refused."""

    def test_internal_hosts_refused(self):
        from reckon_sales_agent.research.url_safety import UnsafeURL, validate_url
        for url in ("http://169.254.169.254/latest", "http://localhost/sitemap.xml", "http://10.0.0.5/",
                    "https://user:pw@acme.com/", "ftp://acme.com/", "http://[::1]/"):
            with self.assertRaises(UnsafeURL, msg=url):
                validate_url(url, resolver=lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 0))])

    def test_sitemap_helper_never_follows_other_hosts(self):
        xml = '<urlset><url><loc>http://169.254.169.254/</loc></url></urlset>'
        self.assertEqual(sitemap_urls(xml, "https://acme.com/sitemap.xml"), [])


if __name__ == "__main__":
    unittest.main()
