import unittest
from datetime import date

from reckon_sales_agent.contracts.errors import BudgetExceeded, ValidationFailed
from reckon_sales_agent.contracts.providers import ModelSpec, PriceTier, ProviderCapability
from reckon_sales_agent.providers.media.registry import (
    SEED_MODELS,
    ImageModelEntry,
    entry_from_row,
    merge_registry,
)
from reckon_sales_agent.providers.media.routing import RouteRequest, next_fallback, route


def entry(provider, model, tier, price, retention="r1", **kw):
    spec = ModelSpec(provider=provider, model=model, display_name=model, capabilities=[ProviderCapability.IMAGE],
                     pricing=[PriceTier(effective_from=date(2026, 1, 1), unit="image", price=price)],
                     retention_policy=retention, availability=kw.pop("availability", "available"),
                     tenant_allowlist=kw.pop("tenant_allowlist", []))
    return ImageModelEntry(spec=spec, tier=tier, **kw)


REG = [entry("a", "a-eco", "economy", 0.02, priority=1), entry("b", "b-eco", "economy", 0.03, priority=2),
       entry("a", "a-std", "standard", 0.07, priority=1), entry("a", "a-pre", "premium", 0.15, priority=1),
       entry("c", "c-std", "standard", 0.06, retention="r2", priority=5)]


class RoutingTests(unittest.TestCase):
    def req(self, **kw):
        return RouteRequest(company="acme", **kw)

    def test_tier_picks_that_tier_first_by_priority(self):
        self.assertEqual(route(REG, self.req(tier="standard")).primary.key, "a/a-std")
        self.assertEqual(route(REG, self.req(tier="economy")).primary.key, "a/a-eco")
        self.assertEqual(route(REG, self.req(tier="premium")).primary.key, "a/a-pre")

    def test_deterministic(self):
        first = route(REG, self.req(tier="standard"))
        for _ in range(5):
            again = route(list(reversed(REG)), self.req(tier="standard"))
            self.assertEqual((again.primary.key, [e.key for e in again.fallbacks]),
                             (first.primary.key, [e.key for e in first.fallbacks]))

    def test_budget_filters_and_can_exhaust(self):
        self.assertEqual(route(REG, self.req(tier="premium", max_cost_per_image=0.05)).primary.key, "a/a-eco")
        with self.assertRaises(BudgetExceeded):
            route(REG, self.req(max_cost_per_image=0.001))

    def test_language_and_reference_support(self):
        reg = [entry("a", "en-only", "standard", 0.05, languages=["English"]),
               entry("b", "both", "standard", 0.06, languages=["English", "Bangla"], supports_reference=True)]
        self.assertEqual(route(reg, self.req(language="Bangla")).primary.key, "b/both")
        self.assertEqual(route(reg, self.req(needs_reference=True)).primary.key, "b/both")
        with self.assertRaises(ValidationFailed):
            route(reg[:1], self.req(needs_reference=True))

    def test_company_provider_allowlist_and_model_tenant_allowlist(self):
        self.assertEqual(route(REG, self.req(tier="standard", allowed_providers=frozenset({"c"}))).primary.key, "c/c-std")
        reg = [entry("a", "private", "standard", 0.05, tenant_allowlist=["beta"], priority=1), entry("a", "open", "standard", 0.09, priority=2)]
        self.assertEqual(route(reg, self.req()).primary.key, "a/open")
        self.assertEqual(route(reg, RouteRequest(company="beta")).primary.key, "a/private")
        with self.assertRaises(ValidationFailed):
            route(REG, self.req(allowed_providers=frozenset({"nobody"})))

    def test_unavailable_disabled_fake_and_unpriced_never_chosen(self):
        reg = [entry("a", "down", "standard", 0.01, availability="unavailable"),
               entry("a", "off", "standard", 0.02, enabled=False), entry("fake", "f", "standard", 0.0, priority=1),
               entry("a", "ok", "standard", 0.08)]
        self.assertEqual(route(reg, self.req()).primary.key, "a/ok")
        self.assertEqual(route(reg, self.req(allow_fake=True)).primary.key, "fake/f")

    def test_unknown_tier_rejected(self):
        with self.assertRaises(ValidationFailed):
            route(REG, self.req(tier="gold"))

    def test_fallback_is_explicit_logged_and_stays_in_retention_policy(self):
        decision = route(REG, self.req(tier="standard"))
        self.assertEqual([e.key for e in decision.fallbacks], ["a/a-eco", "b/b-eco", "a/a-pre"])
        self.assertNotIn("c/c-std", [e.key for e in decision.fallbacks])          # other retention policy
        step = next_fallback(decision, ["a/a-std"], "provider_unavailable")
        self.assertIsNotNone(step)
        chosen, record = step
        self.assertEqual((record.from_model, record.to_model, record.cross_retention), ("a/a-std", chosen.key, False))
        self.assertIn("provider_unavailable", record.as_log()["reason"])

    def test_fallback_crosses_retention_only_when_allowed(self):
        decision = route(REG, self.req(tier="standard", allow_cross_retention=True))
        self.assertIn("c/c-std", [e.key for e in decision.fallbacks])
        decision = route(REG, self.req(tier="standard"))
        tried = [e.key for e in decision.fallbacks] + ["a/a-std"]
        self.assertIsNone(next_fallback(decision, tried, "x"))

    def test_cross_retention_record_is_flagged(self):
        decision = route(REG, self.req(tier="standard", allow_cross_retention=True))
        tried = ["a/a-std"]
        seen = []
        while True:
            step = next_fallback(decision, tried, "x")
            if step is None:
                break
            seen.append(step[1])
            tried.append(step[0].key)
        self.assertTrue(any(r.cross_retention and r.to_model == "c/c-std" for r in seen))


class RegistryTests(unittest.TestCase):
    def test_seeds_cover_every_tier_and_have_prices(self):
        tiers = {e.tier for e in SEED_MODELS if e.spec.provider != "fake"}
        self.assertEqual(tiers, {"economy", "standard", "premium"})
        for e in SEED_MODELS:
            self.assertGreaterEqual(e.price_per_image(), 0)

    def test_price_is_effective_dated(self):
        e = entry("a", "m", "standard", 0.05)
        e.spec.pricing.append(PriceTier(effective_from=date(2027, 1, 1), unit="image", price=0.09))
        self.assertEqual(e.price_per_image(date(2026, 6, 1)), 0.05)
        self.assertEqual(e.price_per_image(date(2027, 2, 1)), 0.09)
        with self.assertRaises(ValueError):
            e.price_per_image(date(2020, 1, 1))

    def test_rows_override_seeds_and_bad_rows_are_skipped(self):
        rows = [{"provider": "openai", "model": "gpt-image-2.6-flare", "tier": "premium", "price_per_image": 0.5, "enabled": 1},
                {"provider": "x", "model": "bad", "tier": "gold", "price_per_image": 1},
                {"model": "no-provider"}]
        merged = {e.key: e for e in merge_registry(rows)}
        self.assertEqual((merged["openai/gpt-image-2.6-flare"].tier, merged["openai/gpt-image-2.6-flare"].price_per_image()),
                         ("premium", 0.5))
        self.assertNotIn("x/bad", merged)
        self.assertIn("gemini/gemini-2.5-flash-image", merged)

    def test_row_with_allowlist_and_languages(self):
        e = entry_from_row({"provider": "Gemini", "model": "m", "price_per_image": 0.1, "tenant_allowlist": "a\nb",
                            "languages": "English, Bangla", "supports_reference": 1, "enabled": 0})
        self.assertEqual((e.spec.provider, e.spec.tenant_allowlist, e.languages, e.enabled),
                         ("gemini", ["a", "b"], ["English", "Bangla"], False))
        self.assertEqual(e.spec.input_modalities, ["text", "image"])


if __name__ == "__main__":
    unittest.main()
