"""Runs the Node harness for the Social Content Agent screens (tests/content_ui_harness.js): preview rules per channel, calendar
maths, HTML escaping with an attack corpus, call routing with a mock server. Skipped when node is missing."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

HARNESS = Path(__file__).resolve().parent / "content_ui_harness.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node is not installed")
class TestContentUiNode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run([NODE, str(HARNESS)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0 and not r.stdout:
            raise AssertionError(r.stderr)
        cls.results = json.loads(r.stdout)

    def test_every_check_passes(self):
        self.assertEqual({k: v for k, v in self.results.items() if v != "ok"}, {})

    def test_the_harness_ran_the_expected_checks(self):
        for name in ("html builders escape every server value", "reads are GET, writes are POST, each goes to its own module",
                     "calendar: a move keeps the time of day, and refuses past times, old posts and posts already out",
                     "preview: X counts every web address as 23 characters", "pictures go through the server file route and carry no secret"):
            self.assertIn(name, self.results)
        self.assertGreaterEqual(len(self.results), 18)


if __name__ == "__main__":
    unittest.main()
