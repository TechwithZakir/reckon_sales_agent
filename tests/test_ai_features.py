"""Which model each AI feature uses (pure): row order, fallback, Company override rules."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.providers.ai_features import FEATURES, RECOMMENDED, resolve  # noqa: E402

PLATFORM = [{"feature": "classify", "model": "claude-haiku-5-5", "effort": "low"},
            {"feature": "outreach", "model": "claude-opus-5-5", "effort": ""}]
COMPANY = [{"feature": "outreach", "model": "claude-fable-5-2", "effort": "high"}]


class ResolveModel(unittest.TestCase):
    def test_no_feature_or_no_row_uses_the_platform_default(self):
        self.assertEqual(resolve(None, PLATFORM, [], "claude-sonnet-5-5", "medium", True), ("claude-sonnet-5-5", "medium"))
        self.assertEqual(resolve("media", PLATFORM, [], "claude-sonnet-5-5", "low", True), ("claude-sonnet-5-5", "low"))
        self.assertEqual(resolve("not-a-feature", PLATFORM, COMPANY, "m", "low", True), ("m", "low"))
        self.assertEqual(resolve("classify", None, None, "m", "bogus", False), ("m", "medium"))

    def test_a_platform_row_sets_model_and_effort_and_a_blank_effort_keeps_the_default(self):
        self.assertEqual(resolve("classify", PLATFORM, [], "claude-sonnet-5-5", "high", False), ("claude-haiku-5-5", "low"))
        self.assertEqual(resolve("outreach", PLATFORM, [], "claude-sonnet-5-5", "high", False), ("claude-opus-5-5", "high"))

    def test_company_row_wins_only_when_the_vendor_allows_it(self):
        self.assertEqual(resolve("outreach", PLATFORM, COMPANY, "d", "low", True), ("claude-fable-5-2", "high"))
        self.assertEqual(resolve("outreach", PLATFORM, COMPANY, "d", "low", False), ("claude-opus-5-5", "low"))

    def test_a_company_that_replaced_the_model_keeps_that_one_model(self):
        self.assertEqual(resolve("classify", PLATFORM, COMPANY, "company-model", "low", True, company_override_active=True),
                         ("company-model", "low"))

    def test_child_row_objects_work_like_dicts(self):
        class Row:
            feature, model, effort = "media", "claude-haiku-5-5", "low"
        self.assertEqual(resolve("media", [Row()], [], "d", "high", False), ("claude-haiku-5-5", "low"))

    def test_every_feature_has_a_recommendation(self):
        self.assertEqual(set(RECOMMENDED), set(FEATURES))
        self.assertTrue(all(r["model"].startswith("claude-") and r["effort"] in ("low", "medium", "high") for r in RECOMMENDED.values()))


if __name__ == "__main__":
    unittest.main()
