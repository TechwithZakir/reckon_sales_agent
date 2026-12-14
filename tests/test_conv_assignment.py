"""CA1: assignment strategies as pure tables (no Frappe)."""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.conversations import assignment as A  # noqa: E402
from reckon_sales_agent.conversations.types import AgentLoad  # noqa: E402


def L(user, open_count=0, status="Online", capacity=None, last=None):
    return AgentLoad(user=user, open_count=open_count, status=status, capacity=capacity, last_assigned_at=last)


class Eligible(unittest.TestCase):
    def test_table(self):
        rows = [(L("a"), True), (L("a", status="Busy"), False), (L("a", status="Offline"), False),
                (L("a", 3, capacity=3), False), (L("a", 2, capacity=3), True), (L("a", 99, capacity=0), True),
                (L("a", 99, capacity=None), True)]
        for load, want in rows:
            self.assertEqual(A.eligible(load), want, load)


class RoundRobin(unittest.TestCase):
    def test_rotates_in_name_order(self):
        people = [L("c"), L("a"), L("b")]
        last, seen = None, []
        for _ in range(6):
            last = A.pick_assignee(people, "Round robin", last)
            seen.append(last)
        self.assertEqual(seen, ["a", "b", "c", "a", "b", "c"])

    def test_skips_offline_and_full(self):
        people = [L("a"), L("b", status="Offline"), L("c", 5, capacity=5), L("d")]
        self.assertEqual(A.pick_assignee(people, "Round robin", "a"), "d")
        self.assertEqual(A.pick_assignee(people, "Round robin", "d"), "a")

    def test_unknown_last_starts_at_first(self):
        self.assertEqual(A.pick_assignee([L("b"), L("a")], "Round robin", "gone"), "a")

    def test_nobody_available(self):
        self.assertIsNone(A.pick_assignee([L("a", status="Offline")], "Round robin", None))
        self.assertIsNone(A.pick_assignee([], "Round robin", None))

    def test_offline_agent_does_not_skip_the_turn_of_others(self):
        people = [L("a"), L("b", status="Offline"), L("c")]
        self.assertEqual(A.pick_assignee(people, "Round robin", "a"), "c")


class LeastBusy(unittest.TestCase):
    def test_fewest_open(self):
        self.assertEqual(A.pick_assignee([L("a", 3), L("b", 1), L("c", 2)], "Least busy", None), "b")

    def test_tie_goes_to_longest_wait_then_name(self):
        old, new = datetime(2026, 1, 1), datetime(2026, 6, 1)
        self.assertEqual(A.pick_assignee([L("a", 1, last=new), L("b", 1, last=old)], "Least busy", None), "b")
        self.assertEqual(A.pick_assignee([L("b", 1), L("a", 1)], "Least busy", None), "a")  # never assigned = oldest
        self.assertEqual(A.pick_assignee([L("b", 1, last=old), L("a", 1, last=old)], "Least busy", None), "a")

    def test_skips_unfit(self):
        people = [L("a", 0, status="Offline"), L("b", 4, capacity=4), L("c", 9)]
        self.assertEqual(A.pick_assignee(people, "Least busy", None), "c")

    def test_unknown_strategy_or_off(self):
        self.assertIsNone(A.pick_assignee([L("a")], "Off", None))
        self.assertIsNone(A.pick_assignee([L("a")], "Random", None))


if __name__ == "__main__":
    unittest.main()
