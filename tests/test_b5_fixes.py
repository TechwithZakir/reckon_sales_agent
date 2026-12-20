"""B5 acceptance-run fixes: key problems in plain words, honest AI badge and usage, health check, inbox/analytics, loading."""
import re
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from reckon_sales_agent.agents.analytics_media import only_reviewable, summarise_waits  # noqa: E402
from reckon_sales_agent.discovery.plain_failure import (  # noqa: E402
    NEEDS_SEARCH_KEY,
    ai_badge,
    plain_discovery_failure,
    smart_sources_problem,
)
from reckon_sales_agent.enrichment.explain import explain_provenance  # noqa: E402
from reckon_sales_agent.observability.alerts import Thresholds  # noqa: E402
from reckon_sales_agent.providers import llm  # noqa: E402

PAGES = ROOT / "reckon_sales_agent" / "reckon_sales_agent" / "page"


class PlainFailure(unittest.TestCase):
    def test_missing_key_is_a_sentence_for_the_admin(self):
        text = plain_discovery_failure("not_permitted", "Every lead source failed. Last: No Brave Search API key is configured.")
        self.assertEqual(text, NEEDS_SEARCH_KEY)
        self.assertIn("administrator", text)
        self.assertNotIn("not_permitted", text)

    def test_other_failures_stay_as_they_are(self):
        self.assertEqual(plain_discovery_failure("timeout", "The search timed out."), "")

    def test_smart_sources_needs_key_only_when_every_source_is_unusable(self):
        err = "No Brave Search API key is configured."
        self.assertEqual(smart_sources_problem([err, err]), NEEDS_SEARCH_KEY)
        self.assertEqual(smart_sources_problem([err, None]), "")
        self.assertTrue(smart_sources_problem([]))  # nothing switched on

    def test_no_key_value_can_appear(self):
        secret = "BSA-secret-123"
        self.assertNotIn(secret, plain_discovery_failure("auth", f"bad key {secret} did not accept"))


class AiBadge(unittest.TestCase):
    def test_badge_follows_a_usable_key(self):
        self.assertEqual(ai_badge(enabled=True, usable=True, blocked_reason=None)["state"], "on")
        self.assertEqual(ai_badge(enabled=True, usable=True, blocked_reason="rejected")["state"], "rejected")
        self.assertEqual(ai_badge(enabled=True, usable=False, blocked_reason=None)["label"], "AI needs a key")
        self.assertEqual(ai_badge(enabled=False, usable=True, blocked_reason=None)["state"], "off")


class RejectedCallNotCounted(unittest.TestCase):
    def setUp(self):
        self.refunds = []
        fake = types.ModuleType("reckon_sales_agent.usage")
        fake.refund_rejected_ai_call = lambda: self.refunds.append(1) or True
        self._old = sys.modules.get("reckon_sales_agent.usage")
        sys.modules["reckon_sales_agent.usage"] = fake

    def tearDown(self):
        if self._old is None:
            sys.modules.pop("reckon_sales_agent.usage", None)
        else:
            sys.modules["reckon_sales_agent.usage"] = self._old

    def test_rejected_key_takes_the_reserved_call_back(self):
        llm._pause_ai("invalid x-api-key", "platform:anthropic")
        self.assertEqual(self.refunds, [1])

    def test_only_account_problems_refund(self):
        self.assertTrue(llm.blocks_account(401, "invalid x-api-key"))
        self.assertFalse(llm.blocks_account(500, "oops"))

    def test_usage_module_refunds_on_rejection_only(self):
        src = (ROOT / "reckon_sales_agent" / "usage.py").read_text(encoding="utf-8")
        self.assertIn("def refund_rejected_ai_call", src)
        self.assertIn("_remember_ai_reserve(usage_type, row.name)", src)


class HealthCheck(unittest.TestCase):
    def test_any_failed_background_job_raises_an_alert(self):
        self.assertEqual(Thresholds().failed_jobs, 0)  # 19 failed used to be under the old limit of 20

    def test_nineteen_failed_jobs_raise_the_alert(self):
        from reckon_sales_agent.observability.alerts import evaluate
        from reckon_sales_agent.observability.metrics import OpsSnapshot, Section

        snapshot = OpsSnapshot(generated_at=1000.0, company=None)
        snapshot.sections["queue"] = Section("queue", True, "platform", {"depth": 0, "oldest_age_seconds": 0, "failed_jobs": 19})
        self.assertIn("worker_failed_jobs", {a.code for a in evaluate(snapshot)})

    def test_page_does_not_say_fine_with_failures(self):
        js = (PAGES / "operations_dashboard" / "operations_dashboard.js").read_text(encoding="utf-8")
        self.assertIn("has_problems", js)
        self.assertRegex(js, r"failed_jobs > 0")


class InboxMatchesAnalytics(unittest.TestCase):
    def test_expired_drafts_are_not_counted_as_waiting(self):
        now = datetime(2026, 12, 19)
        rows = [{"asset": f"A{i}", "revision": 1, "approval_status": "pending_approval", "creation": now - timedelta(hours=100)}
                for i in range(3)]
        rows.append({"asset": "OK", "revision": 1, "approval_status": "approved", "creation": now - timedelta(hours=5),
                     "approved_on": now})
        shown = only_reviewable(rows, lambda asset, revision: asset == "A0")
        waits = summarise_waits(shown, now)
        self.assertEqual(waits.pending, 1)
        self.assertEqual(waits.decided, 1)

    def test_a_failing_check_keeps_the_row(self):
        def boom(asset, revision):
            raise RuntimeError

        rows = [{"asset": "A", "revision": 1, "approval_status": "pending_approval", "creation": datetime(2026, 1, 1)}]
        self.assertEqual(len(only_reviewable(rows, boom)), 1)


class HowSure(unittest.TestCase):
    def test_source_names_are_plain_and_missing_confidence_stays_unknown(self):
        rows = explain_provenance({"phone": {"source": "brave_llm_context", "retention_days": 30}}, {"phone": "0123"})
        self.assertEqual(rows[0]["confidence"], "unknown")
        self.assertNotIn("brave llm", rows[0]["source"])
        js = (PAGES / "sales_review" / "sales_review.js").read_text(encoding="utf-8")
        self.assertIn('unknown: __("Not checked yet")', js)


class Loading(unittest.TestCase):
    NAMES = ("sales_templates", "sales_analytics", "sales_channels", "sales_setup", "operations_dashboard", "sales_review")

    def test_each_page_shows_a_loading_message_and_uses_aura_variables(self):
        for name in self.NAMES:
            js = (PAGES / name / f"{name}.js").read_text(encoding="utf-8")
            css = (PAGES / name / f"{name}.css").read_text(encoding="utf-8")
            self.assertIn('class="rsa-loading"', js, name)
            block = css[css.index(".rsa-loading"):]
            self.assertIn("--aura-", block, name)
            self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b", block), name)
            self.assertNotIn("style=", js[js.index('class="rsa-loading"') - 40:js.index('class="rsa-loading"') + 300], name)


class FindCustomersPage(unittest.TestCase):
    def test_smart_sources_badge_and_failure_text(self):
        js = (PAGES / "lead_finder" / "lead_finder.js").read_text(encoding="utf-8")
        self.assertIn('__("Needs a search key")', js)
        self.assertIn("ai_badge", js)
        self.assertNotIn('<b>${e(j.error_code || __("Failed"))}</b>', js)


if __name__ == "__main__":
    unittest.main()
