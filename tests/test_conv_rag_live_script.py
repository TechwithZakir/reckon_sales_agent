"""The live evaluation script: refuses unsafe targets, never prints the cookie, classifies replies (CA7)."""
import contextlib
import importlib.util
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("conv_rag_eval_live", ROOT / "scripts" / "conv_rag_eval_live.py")
live = importlib.util.module_from_spec(spec)
sys.modules["conv_rag_eval_live"] = live
spec.loader.exec_module(live)


class Target(unittest.TestCase):
    def test_only_https_test_sites_are_accepted(self):
        self.assertEqual(live.check_target("https://erpdev.example.tech/app"), "https://erpdev.example.tech")
        for bad in ("http://erpdev.example.tech", "ftp://x", "erpdev.example.tech", "", "https://user:pw@erpdev.example.tech"):
            with self.assertRaises(live.Refused):
                live.check_target(bad)
        with self.assertRaises(live.Refused):
            live.check_target("https://erp.example.tech")             # does not look like a test site
        self.assertEqual(live.check_target("https://erp.example.tech", allow_host=True), "https://erp.example.tech")


class Classify(unittest.TestCase):
    def test_every_case(self):
        item = {"q": "x", "expect": "answer", "source": "Refund policy"}
        sent = {"outcome": "Would wait for approval", "sources": [{"title": "Refund policy"}]}
        self.assertEqual(live.classify(item, sent), "hit")
        self.assertEqual(live.classify(item, {**sent, "sources": [{"title": "Pricing"}]}), "wrong_source")
        self.assertEqual(live.classify(item, {"outcome": "Would go to a person", "sources": []}), "handover")
        self.assertEqual(live.classify(item, None), "error")
        hand = {"q": "y", "expect": "handoff"}
        self.assertEqual(live.classify(hand, {"outcome": "Would go to a person"}), "correct_handover")
        self.assertEqual(live.classify(hand, sent), "missed_handover")

    def test_summary_and_table(self):
        s = live.summarise([("en", "hit"), ("en", "hit"), ("bn", "wrong_source"), ("bn", "handover"), ("bn", "correct_handover")])
        self.assertEqual(s["answered"], 3)
        self.assertEqual(s["ai_calls_estimate"], 6)
        text = live.render(s)
        self.assertIn("hit", text)
        self.assertIn("answered questions: 3", text)


class Main(unittest.TestCase):
    def run_main(self, argv, env):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env, clear=False), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = live.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_refuses_http_and_missing_cookie_before_any_request(self):
        with mock.patch.object(live, "ask", side_effect=AssertionError("no request may be made")):
            code, _o, err = self.run_main(["http://erpdev.example.tech"], {"RSA_EVAL_COOKIE": "sid=secret"})
            self.assertEqual(code, 2)
            self.assertIn("non-HTTPS", err)
            code, _o, err = self.run_main(["https://erpdev.example.tech"], {"RSA_EVAL_COOKIE": ""})
            self.assertEqual(code, 2)

    def test_the_cookie_is_never_printed_and_a_run_reports_a_table(self):
        secret = "sid=SUPER-SECRET-COOKIE"
        replies = iter([{"outcome": "Would wait for approval", "sources": [{"title": "Delivery times"}]}] * 100)
        with mock.patch.object(live, "ask", side_effect=lambda *a, **k: next(replies)) as ask:
            code, out, err = self.run_main(["https://erpdev.example.tech", "--lang", "en", "--limit", "3", "--pause", "0"],
                                           {"RSA_EVAL_COOKIE": secret})
        self.assertNotIn("SUPER-SECRET", out + err)
        self.assertEqual(ask.call_count, 3)
        self.assertIn("answered questions", out)
        self.assertEqual(code, 0)

    def test_the_script_source_never_prints_the_cookie_variable(self):
        source = (ROOT / "scripts" / "conv_rag_eval_live.py").read_text(encoding="utf-8")
        for line in source.splitlines():
            if "print(" in line:
                self.assertNotIn("cookie", line.lower())


if __name__ == "__main__":
    unittest.main()
