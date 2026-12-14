"""The Conversation Agent load script: its guards and its early stop, against a fake server (no network)."""
import asyncio
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("conv_load_test_under_test", ROOT / "scripts" / "conv_load_test.py")
load = importlib.util.module_from_spec(spec)
sys.modules["conv_load_test_under_test"] = load
spec.loader.exec_module(load)


class Guards(unittest.TestCase):
    def test_production_is_refused_even_when_acknowledged(self):
        self.assertIn("production", load.validate("https://app.reckon.tech", 2, 5, True, "widget"))

    def test_it_needs_the_acknowledgement_https_and_sane_numbers(self):
        self.assertIn("understand", load.validate("https://sandbox.example.com", 2, 5, False))
        self.assertIn("https", load.validate("http://sandbox.example.com", 2, 5, True))
        self.assertIn("Concurrency", load.validate("https://sandbox.example.com", 99, 5, True))
        self.assertIn("Requests", load.validate("https://sandbox.example.com", 2, 99999, True, "inbox"))
        self.assertIsNone(load.validate("https://sandbox.example.com", 2, 50, True, "inbox"))

    def test_the_widget_scenario_stays_under_the_widgets_own_new_chat_limit(self):
        from reckon_sales_agent.conversations.widget import abuse

        self.assertLess(load.MAX_SESSIONS, abuse.DEFAULT_LIMITS["open"]["ip"])
        self.assertIn("Sessions", load.validate("https://sandbox.example.com", 2, load.MAX_SESSIONS + 1, True, "widget"))
        self.assertIsNone(load.validate("https://sandbox.example.com", 2, load.MAX_SESSIONS, True, "widget"))

    def test_main_refuses_without_the_key_or_token_before_any_network_call(self):
        self.assertEqual(load.main(["widget", "--base-url", "https://sandbox.example.com", "--i-understand-this-is-not-production"]), 2)
        self.assertEqual(load.main(["inbox", "--base-url", "https://sandbox.example.com", "--i-understand-this-is-not-production"]), 2)

    def test_the_synthetic_text_says_it_is_a_test(self):
        self.assertIn("ignore", load.SYNTHETIC_TEXT.lower())


class FakeServer:
    def __init__(self, fail_after=None, limit_after=None):
        self.calls = []
        self.fail_after, self.limit_after = fail_after, limit_after

    def __call__(self, url, body, headers):
        self.calls.append((url.rsplit(".", 1)[-1], body))
        n = len(self.calls)
        if self.limit_after is not None and n > self.limit_after:
            return 429, {"ok": False, "error": "slow down"}, 0.01
        if self.fail_after is not None and n > self.fail_after:
            return 500, None, 0.01
        name = url.rsplit(".", 1)[-1]
        if name == "widget_open":
            return 200, {"ok": True, "data": {"token": "v1.fake.token"}}, 0.01
        if name == "list_conversations":
            return 200, {"message": {"data": {"rows": [{"name": "SC-1"}]}}}, 0.01
        return 200, {"ok": True, "data": {}}, 0.01


class Runs(unittest.TestCase):
    def setUp(self):
        load.MAX_RATE_PER_SECOND = 100000          # no real waiting in tests
        self._sleep = asyncio.sleep

        async def quick(_seconds):
            await self._sleep(0)
        load.asyncio.sleep = quick
        self.addCleanup(lambda: setattr(load.asyncio, "sleep", self._sleep))

    def test_the_widget_scenario_opens_sends_and_polls_twice_per_session(self):
        server = FakeServer()
        out = asyncio.run(load.run_widget("https://sandbox.example.com", "K" * 24, 3, 2, call=server))
        names = [n for n, _b in server.calls]
        self.assertEqual((names.count("widget_open"), names.count("widget_send"), names.count("widget_poll")), (3, 3, 6))
        self.assertFalse(out["stopped_early"])
        self.assertTrue(all(b["text"].startswith(load.SYNTHETIC_TEXT) for n, b in server.calls if n == "widget_send"))

    def test_the_run_stops_when_the_limiter_answers(self):
        server = FakeServer(limit_after=2)
        out = asyncio.run(load.run_widget("https://sandbox.example.com", "K" * 24, 18, 2, call=server))
        self.assertTrue(out["stopped_early"])
        self.assertIn("limit", out["stop_reason"])
        self.assertLess(len(server.calls), 18 * 4)

    def test_the_inbox_scenario_stops_on_errors(self):
        out = asyncio.run(load.run_inbox("https://sandbox.example.com", "k:s", 200, 2, call=FakeServer(fail_after=10)))
        self.assertTrue(out["stopped_early"])
        self.assertIn("failed", out["stop_reason"])

    def test_the_summary_holds_numbers_only(self):
        out = asyncio.run(load.run_inbox("https://sandbox.example.com", "key:secret", 20, 2, call=FakeServer()))
        blob = repr(out)
        for needle in ("secret", "SC-1", "token"):
            self.assertNotIn(needle, blob)


if __name__ == "__main__":
    unittest.main()
