"""Release engineering sanity: workflow, scripts, runbooks and the scanners. Nothing here runs a release."""
import asyncio
import importlib.util
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def workflow():
    try:
        import yaml
    except ImportError:
        return None
    return yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))


class WorkflowTests(unittest.TestCase):
    def test_workflow_is_valid_least_privilege_and_keeps_every_job(self):
        data = workflow()
        if data is None:
            self.skipTest("PyYAML not installed")
        self.assertEqual(data["permissions"], {"contents": "read"})
        self.assertTrue({"unit", "bench", "secrets", "dependencies"} <= set(data["jobs"]))
        self.assertIn("concurrency", data)
        for name, job in data["jobs"].items():
            self.assertIn("timeout-minutes", job, name)

    def test_actions_use_a_version_or_sha_never_a_branch(self):
        text = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for ref in re.findall(r"uses:\s*[\w./-]+@([\w.]+)", text):
            self.assertNotIn(ref, ("main", "master", "latest"))

    def test_bench_job_migrates_twice_and_imports_every_module(self):
        text = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertGreaterEqual(text.count("migrate"), 2)
        self.assertIn("observability.smoke.import_all", text)

    def test_every_codeowners_path_exists(self):
        for line in (REPO / ".github" / "CODEOWNERS").read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                path = line.split()[0].lstrip("/")
                self.assertTrue((REPO / path).exists(), path)

    def test_license_allowlist_is_valid_json_with_the_expected_keys(self):
        data = json.loads((REPO / ".github" / "license-allowlist.json").read_text(encoding="utf-8"))
        self.assertTrue(data["allowed"] and isinstance(data["exceptions"], dict))


class ScriptTests(unittest.TestCase):
    def sh(self, name):
        return (SCRIPTS / name).read_text(encoding="utf-8")

    def test_shell_scripts_are_strict_and_parse(self):
        bash = shutil.which("bash")
        for name in ("release.sh", "rollback.sh", "restore_drill.sh"):
            text = self.sh(name)
            self.assertIn("set -euo pipefail", text, name)
            if bash:
                done = subprocess.run([bash, "-n", str(SCRIPTS / name)], capture_output=True)
                self.assertEqual(done.returncode, 0, (name, done.stderr))

    def test_release_follows_the_required_order(self):
        text = "\n".join(line for line in self.sh("release.sh").splitlines() if not line.lstrip().startswith("#"))
        order = ["CI_CONFIRMED", "backup --compress", "previous_commit", "pull --ff-only", "migrate", "supervisorctl restart",
                 "smoke_test.py", "release_manifest.json", "known_good_commits"]
        positions = [text.index(item) for item in order]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("list-apps", text)                 # migrates only sites that have the app
        self.assertNotIn("--force", text)
        self.assertNotIn("push", text.replace("pull", ""))

    def test_rollback_does_not_restore_data_by_itself(self):
        text = self.sh("rollback.sh")
        self.assertNotIn("bench --site \"$site\" restore", text)
        self.assertIn("known_good", text)

    def test_restore_drill_only_touches_a_throwaway_site(self):
        text = self.sh("restore_drill.sh")
        self.assertIn("*.localhost|*.test", text)
        self.assertNotIn("password=", text.lower().replace("db_root_password=", ""))

    def test_restore_drill_checks_secrets_and_real_table_names(self):
        text = self.sh("restore_drill.sh")
        for needle in ("tabCRM Lead", "tabSales Conversation", "tabMedia Generation Job", "auth_decrypt_report", "encryption_key"):
            self.assertIn(needle, text)
        self.assertNotIn("tabMedia Job", text)
        self.assertNotIn("echo \"$key", text)  # the key is never printed

    def test_count_undecryptable_reports_counts_only(self):
        from reckon_sales_agent.observability.smoke import count_undecryptable

        def decrypt(v):
            if v == "bad":
                raise ValueError("secret-value-should-not-leak")
            return v

        self.assertEqual(count_undecryptable(["a", "bad", "b"], decrypt), {"checked": 3, "undecryptable": 1})
        self.assertEqual(count_undecryptable([], decrypt), {"checked": 0, "undecryptable": 0})

    def test_load_test_refuses_production_and_unsafe_limits(self):
        lt = load("load_test")
        self.assertIsNotNone(lt.validate("https://app.reckon.tech", 2, 10, True))
        self.assertIsNotNone(lt.validate("https://erpdev.reckon.tech", 2, 10, False))
        self.assertIsNotNone(lt.validate("https://erpdev.reckon.tech", 99, 10, True))
        self.assertIsNotNone(lt.validate("https://erpdev.reckon.tech", 2, 10**6, True))
        self.assertIsNone(lt.validate("https://erpdev.reckon.tech", 4, 200, True))

    def test_load_test_stops_early_when_calls_fail(self):
        lt = load("load_test")
        lt.MAX_RATE_PER_SECOND = 10_000
        out = asyncio.run(lt.run("https://x.test", "", 2, 100, call=lambda url, token: (False, 0.01)))
        self.assertTrue(out["stopped_early"])
        self.assertLess(out["requests"], 100)

    def test_smoke_test_checks_and_fails_on_a_leak_or_a_500(self):
        st = load("smoke_test")

        def good(url, method="GET", data=None, headers=None, timeout=20):
            if url.endswith("ping"):
                return 200, '{"message":"pong"}'
            if "get_dashboard" in url or "media_event" in url:
                return 403, "{}"
            return 200, "<html>login</html>"

        self.assertTrue(all(ok for _n, ok, _d in st.run_checks("https://s.test", fetcher=good)))

        def broken(url, method="GET", data=None, headers=None, timeout=20):
            return (500, "sk-" + "a" * 40) if "get_dashboard" in url else good(url, method, data, headers)

        failed = [n for n, ok, _d in st.run_checks("https://s.test", fetcher=broken) if not ok]
        self.assertTrue(any("anonymous" in n for n in failed))
        self.assertTrue(any("secret" in n for n in failed))
        self.assertEqual(st.main(["--base-url", "http://insecure.example"]), 2)

    def test_smoke_test_accepts_a_503_only_from_a_webhook_that_is_switched_off(self):
        st = load("smoke_test")

        def webhook(reply):
            def fetcher(url, method="GET", data=None, headers=None, timeout=20):
                return (503, reply) if "media_event" in url else (403, "{}")

            return dict((n, ok) for n, ok, _d in st.run_checks("https://s.test", fetcher=fetcher))["unsigned webhook is refused"]

        self.assertTrue(webhook('{"message":{"reason":"This address is not switched on."}}'))
        self.assertFalse(webhook("<html>Service Unavailable</html>"))


class ScannerTests(unittest.TestCase):
    def test_secret_scan_finds_real_shapes_and_ignores_placeholders(self):
        ss = load("secret_scan")
        live = "key = '" + "sk-" + "A1b2C3d4" * 5 + "'"
        self.assertTrue(ss.scan_text(live))
        self.assertTrue(ss.scan_text("-----BEGIN " + "RSA PRIVATE KEY-----"))
        self.assertFalse(ss.scan_text("token = 'your_token_here_xxxxxxxxxxxxxxxxxxxxxxxx'"))
        self.assertFalse(ss.scan_text("api_key = os.environ['KEY']"))

    def test_the_repository_itself_is_clean(self):
        self.assertEqual(load("secret_scan").scan(), [])

    def test_license_check_allows_permissive_and_rejects_copyleft_and_unknown(self):
        lc = load("license_check")
        policy = lc.load_policy()
        pkgs = [{"Name": "a", "License": "MIT License"}, {"Name": "b", "License": "Apache-2.0"},
                {"Name": "c", "License": "GNU General Public License v3"}, {"Name": "d", "License": "UNKNOWN"},
                {"Name": "certifi", "License": "UNKNOWN"}]
        bad = lc.violations(pkgs, policy)
        self.assertEqual(len(bad), 2)
        self.assertTrue(bad[0].startswith("c") and bad[1].startswith("d"))

    def test_declared_requirements_lists_pyproject_dependencies(self):
        deps = load("declared_requirements").declared()
        self.assertTrue(any(d.startswith("pydantic") for d in deps))


class DocsTests(unittest.TestCase):
    def test_runbooks_and_release_docs_exist_and_cover_the_required_incidents(self):
        for name in ("deployment", "rollback", "backup-restore", "incident-response", "secret-rotation"):
            self.assertTrue((REPO / "docs" / "runbooks" / f"{name}.md").exists(), name)
        text = (REPO / "docs" / "runbooks" / "incident-response.md").read_text(encoding="utf-8").lower()
        for topic in ("drive access revoked", "provider outage", "cost running away", "stuck queue"):
            self.assertIn(topic, text)

    def test_acceptance_doc_maps_all_fifteen_steps_to_existing_tests(self):
        text = (REPO / "docs" / "release" / "acceptance-17-5.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| (\d+) \|", text, re.M)
        self.assertEqual(rows, [str(i) for i in range(1, 16)])
        for name in set(re.findall(r"`(test_[a-z0-9_]+\.py)`", text)):
            self.assertTrue((REPO / "tests" / name).exists(), name)


if __name__ == "__main__":
    unittest.main()
