"""Gate B6: the scan configuration and helpers stay valid."""
from __future__ import annotations

import re
import sys

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import licence_report  # noqa: E402
import license_check  # noqa: E402


class ScanTests(unittest.TestCase):
    def test_gitleaks_config_parses_and_extends_defaults(self):
        data = tomllib.loads((REPO / ".gitleaks.toml").read_text(encoding="utf-8"))
        self.assertTrue(data["extend"]["useDefault"])
        for pattern in data["allowlist"]["paths"] + data["allowlist"]["regexes"]:
            re.compile(pattern)

    def test_scan_workflow_pins_tools_and_actions(self):
        text = (REPO / ".github" / "workflows" / "security-scans.yml").read_text(encoding="utf-8")
        self.assertRegex(text, r'GITLEAKS_VERSION: "\d+\.\d+\.\d+"')
        self.assertIn("sha256sum -c", text)
        self.assertIn("fetch-depth: 0", text)
        for ref in re.findall(r"uses:\s*[\w./-]+@([\w.]+)", text):
            self.assertNotIn(ref, ("main", "master", "latest"))

    def test_ci_audit_tools_are_pinned(self):
        text = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for tool in ("pip-audit", "pip-licenses", "cyclonedx-bom"):
            self.assertRegex(text, rf'"{tool}==\d')

    def test_gpl_family_is_named_copyleft_and_fails(self):
        policy = license_check.load_policy()
        bad = license_check.violations([{"Name": "x", "License": "GNU Affero General Public License v3"},
                                        {"Name": "y", "License": "MIT"}], policy)
        self.assertEqual(len(bad), 1)
        self.assertIn("COPYLEFT", bad[0])

    def test_licence_report_detects_copyleft(self):
        for text in ("GPLv3", "AGPL-3.0-only", "LGPL-2.1", "GNU General Public License v2", "SSPL"):
            self.assertTrue(licence_report.is_copyleft(text), text)
        for text in ("MIT", "Apache-2.0", "BSD-3-Clause", "Apache 2.0"):
            self.assertFalse(licence_report.is_copyleft(text), text)
        self.assertEqual(licence_report.package_name("google-genai>=1.0"), "google-genai")


if __name__ == "__main__":
    unittest.main()
