"""Metrics registry (design 16): tolerant of absent or broken providers, Company-scoped, secret-free, pure summaries."""
import json
import tempfile
import unittest
from pathlib import Path

from reckon_sales_agent.observability import metrics as M


class RegistryTests(unittest.TestCase):
    def registry(self, **fns):
        reg = M.Registry()
        for name, fn in fns.items():
            reg.register(name, fn, company_scoped=getattr(fn, "scoped", False))
        return reg

    def test_every_section_name_in_the_design_has_a_default_provider(self):
        self.assertEqual(set(M.default_registry().names()), set(M.SECTIONS))

    def test_a_missing_module_is_reported_not_raised(self):
        snap = M.default_registry().collect(None, now=1000.0)
        # video metrics may not exist yet; the collection must still complete with every section present
        self.assertEqual(set(snap.sections), set(M.SECTIONS))
        for name in ("video",):
            section = snap.sections[name]
            if not section.available:
                self.assertIn("Not available", section.note)
                self.assertNotIn("/", section.note)         # no paths or tracebacks

    def test_a_provider_that_raises_does_not_blank_the_others(self):
        def boom(**kw):
            raise RuntimeError("secret token ya29.LEAK at /home/frappe")

        snap = self.registry(a=lambda **kw: {"x": 1}, b=boom).collect(None)
        self.assertTrue(snap.sections["a"].available)
        self.assertFalse(snap.sections["b"].available)
        self.assertNotIn("LEAK", json.dumps(snap.to_dict()))
        self.assertIn("RuntimeError", snap.sections["b"].note)

    def test_a_company_snapshot_leaves_out_site_wide_sections(self):
        scoped = lambda company=None: {"company_seen": company}   # noqa: E731
        scoped.scoped = True
        reg = self.registry(runtime=scoped, queue=lambda **kw: {"depth": 99})
        snap = reg.collect("Acme")
        self.assertEqual(snap.sections["runtime"].data, {"company_seen": "Acme"})
        self.assertFalse(snap.sections["queue"].available)
        self.assertEqual(snap.sections["queue"].data, {})
        self.assertEqual(snap.get("queue"), {})
        self.assertEqual(snap.sections["queue"].scope, "company")

    def test_platform_snapshot_calls_providers_without_a_company(self):
        seen = {}
        reg = self.registry(runtime=lambda **kw: seen.setdefault("kw", kw) or {})
        reg.collect(None)
        self.assertEqual(seen["kw"], {})

    def test_values_are_reduced_to_plain_json(self):
        class Holder:
            token = "ya29.LEAK"

        snap = self.registry(a=lambda **kw: {"obj": Holder(), "n": 1, "nested": {"l": [1, Holder()]}}).collect(None)
        text = json.dumps(snap.to_dict())
        self.assertNotIn("LEAK", text)
        self.assertEqual(snap.sections["a"].data["n"], 1)

    def test_the_real_runtime_summary_is_accepted_as_a_section(self):
        from reckon_sales_agent.runtime.observability import summarise

        reg = self.registry(runtime=lambda **kw: summarise([{"status": "completed", "started_epoch": 1, "finished_epoch": 5}], 100.0))
        snap = reg.collect(None, now=100.0)
        self.assertEqual(snap.get("runtime")["total"], 1)

    def test_the_real_media_summary_is_accepted_as_a_section(self):
        from reckon_sales_agent.media.metrics import build_snapshot

        class Source:
            def jobs_by_status(self): return {"queued": 2}
            def usage_totals(self): return {"images": 3, "total": 0.12, "by_provider": {"openai": 0.12}}
            def metric_totals(self): return {"fallbacks": 1, "calls": 4, "errors": {"429": 2}, "latencies": [100, 200]}
            def upload_totals(self): return {"failures": 1, "retries": 2, "verification_failures": 0}
            def orphaned_temp_files(self): return 0
            def revoked_connections(self): return 1
            def cleanup_failures(self): return 0

        snap = self.registry(media=lambda **kw: build_snapshot(Source(), 1.0)).collect(None)
        self.assertEqual(snap.get("media")["fallback_rate"], 0.25)


class PureSummaryTests(unittest.TestCase):
    def test_queue_depth_and_age(self):
        out = M.summarise_queues([{"name": "short", "count": 3, "oldest_epoch": 900.0, "failed": 1},
                                  {"name": "long", "count": 0, "oldest_epoch": 100.0, "failed": 0}], now=1000.0)
        self.assertEqual((out["depth"], out["oldest_age_seconds"], out["failed_jobs"]), (3, 100, 1))
        self.assertEqual(out["queues"]["long"]["oldest_age_seconds"], 0, "an empty queue has no age")

    def test_database_and_worker_errors_are_counted(self):
        out = M.summarise_errors(["x OperationalError (1205) Lock wait timeout", "run_media_job boom", "nothing", "Deadlock found"])
        self.assertEqual((out["errors_last_hour"], out["database_errors_last_hour"], out["worker_failures_last_hour"]), (4, 2, 1))

    def test_drive_numbers(self):
        out = M.summarise_drive([{"status": "Connected"}, {"status": "Revoked"}, {"status": "Expired"}],
                                [{"status": "completed"}, {"status": "failed", "error_code": "verification"},
                                 {"status": "Failed", "error_code": "x", "cleanup_failed": 1}, {"status": "completed"}])
        self.assertEqual(out["revoked_connections"], 2)
        self.assertEqual((out["upload_jobs"], out["upload_failures"], out["upload_failure_rate"]), (4, 2, 0.5))
        self.assertEqual((out["verification_failures"], out["cleanup_failures"]), (1, 1))

    def test_empty_inputs_give_zeros_not_errors(self):
        self.assertEqual(M.summarise_drive([], [])["upload_failure_rate"], 0.0)
        self.assertEqual(M.summarise_queues([], 1.0)["depth"], 0)
        self.assertEqual(M.summarise_errors([])["errors_last_hour"], 0)


class ReleaseManifestTests(unittest.TestCase):
    def test_a_manifest_gives_version_commit_and_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "release_manifest.json"
            path.write_text(json.dumps({"version": "0.2.0", "commit": "ab12cd34" * 5, "deployed_at": "2026-12-14 09:00",
                                        "deployed_epoch": 1000, "migration_status": "ok", "smoke_status": "passed",
                                        "known_good_commit": "ee" * 20, "extra": "ignored", "token": "ya29.LEAK"}), encoding="utf-8")
            out = M.release_snapshot(path, now=1000 + 7200)
        self.assertTrue(out["manifest"])
        self.assertEqual((out["version"], out["smoke_status"], out["age_hours"]), ("0.2.0", "passed", 2.0))
        self.assertLessEqual(len(out["commit"]), 40)
        self.assertNotIn("LEAK", json.dumps(out))

    def test_no_manifest_or_a_broken_one_is_reported_calmly(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(M.release_snapshot(Path(tmp) / "none.json")["manifest"])
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            self.assertEqual(M.release_snapshot(bad)["migration_status"], "unreadable")

    def test_the_version_comes_from_pyproject(self):
        self.assertRegex(M._version(), r"^\d+\.\d+")


if __name__ == "__main__":
    unittest.main()
