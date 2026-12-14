"""SC3's implementations of SC1's ports: IdeaGenerator, VariantWriter, ToneChecker, MetricsReader."""
import unittest
from datetime import datetime

from content_ai_world import FACTS, ai, ctx

from reckon_sales_agent.content_studio import metrics as m
from reckon_sales_agent.content_studio import ports
from reckon_sales_agent.content_studio.ai import ports_impl


def build(service=None, **ctx_kw):
    service = service or ai()
    seen = {}

    def context_for(company, language):
        seen["company"] = company
        return ctx(company=company, language=language, **ctx_kw)

    kw = dict(context_for=context_for, ai_for=lambda company: service[0])
    return kw, service, seen


class PortTests(unittest.TestCase):
    def test_idea_generator(self):
        kw, service, seen = build()
        ideas = ports_impl.AiIdeaGenerator(**kw).generate(ports.IdeaRequest("Acme Ltd", "winter", 3, "English", campaign="Eid", seasonal_hint="Eid week"))
        self.assertEqual((len(ideas), seen["company"]), (3, "Acme Ltd"))
        self.assertIsInstance(ideas[0], ports.Idea)
        self.assertEqual(ideas[0].source, "ai")
        self.assertIn("Eid", service[1].calls[0]["user"])

    def test_variant_writer_returns_port_drafts_in_channel_order(self):
        kw, *_ = build()
        drafts = ports_impl.AiVariantWriter(**kw).write(ports.VariantRequest("Acme Ltd", "Bangla", ("facebook", "x"), brief="শীত", brand_tone="warm"))
        self.assertEqual([d.channel for d in drafts], ["facebook", "x"])
        self.assertIsInstance(drafts[0], ports.VariantDraft)

    def test_request_knowledge_cannot_back_a_price(self):
        kw, service, _ = build()
        request = ports.VariantRequest("Acme Ltd", "English", ("facebook",), brief="x y z", knowledge=("Blankets cost 77 Tk",))
        self.assertNotIn("77", " ".join(f.text for f in FACTS))
        service[1].script.append({"caption": "Blankets only 77 Tk"})
        ports_impl.AiVariantWriter(**kw).write(request)
        result = ports_impl.AiToneChecker(**kw).check(ports.ToneRequest("Acme Ltd", "English", (ports.VariantDraft("facebook", "Blankets only 77 Tk"),)))
        self.assertTrue(result.blocking)

    def test_tone_checker_maps_severity_and_channel(self):
        kw, *_ = build()
        result = ports_impl.AiToneChecker(**kw).check(ports.ToneRequest("Acme Ltd", "English", (
            ports.VariantDraft("facebook", "Fresh blankets for the cold weeks."), ports.VariantDraft("x", "RivalCo is worse. Only 5 Tk"))))
        self.assertTrue(result.blocking)
        self.assertTrue({"block"} <= {f.severity for f in result.findings})
        self.assertTrue(all(f.severity in ("block", "warn") and f.suggestion and f.channel == "x" for f in result.findings))

    def test_blog_title_and_summary_are_checked_too(self):
        kw, *_ = build()
        long_title = "T" * 200
        result = ports_impl.AiToneChecker(**kw).check(ports.ToneRequest("Acme Ltd", "English", (
            ports.VariantDraft("blog", "A real body text for the blog post.", title=long_title, summary="ok"),)))
        self.assertIn("title_too_long", {f.code for f in result.findings})

    def test_metrics_reader_returns_company_rows_as_epoch_seconds(self):
        stored = [m.MetricRow("V1", "facebook", datetime(2026, 12, 1, 12), None, likes=3, reach=10)]
        seen = {}

        class Store:
            def __init__(self, company):
                seen["company"] = company

            def read(self, since=None, until=None, channel=None):
                seen["args"] = (since, until, channel)
                return stored

        rows = ports_impl.ContentMetricsReader(Store).read("Acme Ltd", 0, 0, "facebook")
        self.assertEqual((seen["company"], seen["args"][2]), ("Acme Ltd", "facebook"))
        self.assertEqual((rows[0].likes, rows[0].captured_at), (3, datetime(2026, 12, 1, 12, tzinfo=m.timezone.utc).timestamp()))

    def test_register_plugs_all_four_into_the_registry(self):
        try:
            ports_impl.register()
            for name in ("idea_generator", "variant_writer", "tone_checker", "metrics_reader"):
                self.assertTrue(ports.get_port(name))
            self.assertIsInstance(ports.get_port("metrics_reader"), ports_impl.ContentMetricsReader)
        finally:
            for name in ("idea_generator", "variant_writer", "tone_checker", "metrics_reader"):
                ports.unregister_port(name)


if __name__ == "__main__":
    unittest.main()
