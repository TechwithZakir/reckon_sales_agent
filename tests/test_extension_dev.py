"""The QA harness under extension/dev/ is not shipped, but it must stay runnable and must not leak into the package."""
from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

EXT = Path(__file__).resolve().parent.parent / "extension"


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ExtensionDevHarnessTest(unittest.TestCase):
    def test_harness_files_parse(self):
        for name in ("mock_server.mjs", "shim.js"):
            r = subprocess.run(["node", "--check", str(EXT / "dev" / name)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_qa_screenshots_stay_small(self):
        for p in (EXT / "dev" / "qa").glob("*.png"):
            self.assertLess(p.stat().st_size, 60_000, p.name)

    def test_dev_folder_is_kept_out_of_the_store_zip_and_the_static_check(self):
        self.assertIn("`dev/`", (EXT / "STORE.md").read_text(encoding="utf-8"))
        self.assertIn('"dev"', (EXT / "tools" / "static_check.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
