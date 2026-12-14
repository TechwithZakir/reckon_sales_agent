"""Runs the Node harness (tests/conv_ui_harness.js): XSS corpus through every builder, pure helpers, GET/POST routing with a
fake server, and the live-update fallback. Skipped when node is missing."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

HARNESS = Path(__file__).resolve().parent / "conv_ui_harness.js"
NODE = shutil.which("node")


def _run() -> dict[str, str]:
    r = subprocess.run([NODE, str(HARNESS)], capture_output=True, text=True, timeout=60)
    if r.returncode != 0 and not r.stdout:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class TestConvUiNode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = _run()

    def test_every_check_passes(self):
        failed = {k: v for k, v in self.results.items() if v != "ok"}
        self.assertEqual(failed, {})

    def test_the_harness_ran_the_expected_checks(self):
        for name in ("formatText xss", "card xss", "message xss", "contact card xss", "reads are GET, writes are POST",
                     "live: polling fallback reports changes and keeps the cursor"):
            self.assertIn(name, self.results)


if __name__ == "__main__":
    unittest.main()
