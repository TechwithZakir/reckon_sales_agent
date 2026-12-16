"""Merging two contacts (CA1): the profile a merged person ends with, and the endpoint the Merge button calls."""

import ast
import unittest
from pathlib import Path

from reckon_sales_agent.conversations.attributes import _folded_profile

ROOT = Path(__file__).resolve().parent.parent / "reckon_sales_agent"


class FoldedProfile(unittest.TestCase):
    def test_asking_to_stop_wins_either_way(self):
        keep = {"consent_state": "Given"}
        drop = {"consent_state": "Withdrawn"}
        self.assertEqual(_folded_profile(keep, drop)["consent_state"], "Withdrawn")
        self.assertEqual(_folded_profile(drop, keep)["consent_state"], "Withdrawn")

    def test_blocked_stays_blocked(self):
        out = _folded_profile({"blocked": 0}, {"blocked": 1, "block_reason": "spam"})
        self.assertEqual((out["blocked"], out["block_reason"]), (1, "spam"))
        self.assertNotIn("blocked", _folded_profile({"blocked": 1}, {"blocked": 0}))

    def test_details_fill_gaps_and_the_kept_person_wins_a_clash(self):
        out = _folded_profile({"attributes_json": '{"plan": "A"}'}, {"attributes_json": '{"plan": "B", "city": "Dhaka"}',
                                                                    "preferred_language": "bn"})
        self.assertEqual(out["attributes_json"], '{"city": "Dhaka", "plan": "A"}')
        self.assertEqual(out["preferred_language"], "bn")

    def test_broken_attributes_do_not_break_a_merge(self):
        self.assertEqual(_folded_profile({"attributes_json": "{oops"}, {"attributes_json": None})["attributes_json"], "{}")


class Endpoint(unittest.TestCase):
    def test_the_merge_button_has_a_server_function(self):
        tree = ast.parse((ROOT / "api_v1_conversations.py").read_text(encoding="utf-8"))
        names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
        self.assertIn("merge_contacts", names)


if __name__ == "__main__":
    unittest.main()
