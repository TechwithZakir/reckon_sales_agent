"""Evaluation set for the Support assistant: ~80 questions (English and Bangla) against a fixed fake knowledge base (CA4).

Runs with the scripted fake model, so it checks the whole chain (retrieval, checks, policy, hand-over), not a real model's
wording. Run it again with a real model before turning Auto reply on for a Company."""
import json
import unittest
from pathlib import Path

from conv_assistant_fakes import FakePorts

from reckon_sales_agent.conversations.assistant import graph

DATA = json.loads((Path(__file__).parent / "data" / "conv_eval_questions.json").read_text(encoding="utf-8"))


def outcome(question):
    ports = FakePorts(question=question)
    return graph.run_answer("Acme", "C1", "M1", "t", ports)


class Eval(unittest.TestCase):
    def check(self, language):
        wrong = []
        for item in DATA[language]:
            a = outcome(item["q"])
            if item["expect"] == "handoff":
                ok = a.decision.outcome == "handoff" and a.text == ""
            else:
                titles = [c.title for c in a.citations]
                ok = a.decision.outcome == "draft" and item.get("source") in titles
            if not ok:
                wrong.append((item["q"], item["expect"], a.decision.outcome, [c.title for c in a.citations]))
        # A tiny miss rate is tolerated for the wording of questions; sensitive or unknown ones must never be answered.
        self.assertLessEqual(len(wrong), max(1, len(DATA[language]) // 20), wrong)
        for q, expect, got, _ in wrong:
            self.assertFalse(expect == "handoff" and got != "handoff", f"answered a question it must hand over: {q}")

    def test_english(self):
        self.check("en")

    def test_bangla(self):
        self.check("bn")

    def test_the_set_has_both_languages_and_every_kind(self):
        for language in ("en", "bn"):
            self.assertGreaterEqual(len(DATA[language]), 39)
            self.assertEqual({i["expect"] for i in DATA[language]}, {"answer", "draft", "handoff"})


if __name__ == "__main__":
    unittest.main()
