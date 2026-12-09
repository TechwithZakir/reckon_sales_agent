import os
import tempfile
import time
import unittest
from pathlib import Path

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.storage import schema as s
from reckon_sales_agent.storage.cleanup import sweep
from reckon_sales_agent.storage.workspace import (
    UnsafePath,
    WorkspaceManager,
    safe_file_name,
    safe_job_id,
)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "scratch"
        self.ws = WorkspaceManager(self.root, retention_hours=24, max_bytes=100)

    def test_path_traversal_rejected(self):
        for job in ("../evil", "a/b", "..", "", "x", "job\\1", "/etc/passwd", "job..id1", None):
            with self.assertRaises(UnsafePath):
                safe_job_id(job)
        for name in ("../x.png", "a/b.png", "..", ".hidden", "C:evil.png", "x\\y", "", "a" * 200, "bad.", "/abs.png", "n..a.png"):
            with self.assertRaises(UnsafePath):
                safe_file_name(name)
        with self.assertRaises(UnsafePath):
            self.ws.file_path("job-12345", "../../outside.png")
        with self.assertRaises(UnsafePath):
            self.ws.write("job-12345", "../outside.png", [b"x"])
        self.assertFalse((self.root.parent / "outside.png").exists())

    def test_write_stays_in_job_dir_and_enforces_size(self):
        path = self.ws.write("job-12345", "a.png", [b"x" * 50])
        self.assertEqual(path.parent, self.root.resolve() / "job-12345")
        with self.assertRaises(ValidationFailed):
            self.ws.write("job-12345", "big.png", [b"x" * 60, b"x" * 60])
        self.assertFalse((path.parent / "big.png").exists())

    def test_workspaces_are_per_job(self):
        a, b = self.ws.write("job-aaaaa", "f.png", [b"1"]), self.ws.write("job-bbbbb", "f.png", [b"2"])
        self.assertNotEqual(a, b)
        self.assertTrue(self.ws.release("job-aaaaa"))
        self.assertTrue(b.exists())

    def test_release_unknown_job_is_false(self):
        self.assertFalse(self.ws.release("job-nothing"))

    def test_release_does_not_follow_symlink_out(self):
        outside = Path(self.tmp.name) / "precious"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep")
        self.root.mkdir()
        try:
            os.symlink(outside, self.root / "job-link01", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        with self.assertRaises(UnsafePath):
            self.ws.job_dir("job-link01")
        self.assertTrue((outside / "keep.txt").exists())


def job(name, status=s.QUALITY_CHECK, verified=False):
    return s.JobSnapshot(name=name, company="acme", status=status, drive_verified=verified)


class SweepTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "scratch"
        self.ws = WorkspaceManager(self.root, retention_hours=24)
        self.now = time.time()

    def make(self, name, age_hours=0):
        path = self.ws.write(name, "f.png", [b"data"])
        old = self.now - age_hours * 3600
        os.utime(path, (old, old))
        os.utime(path.parent, (old, old))

    def test_orphan_swept_only_after_retention(self):
        self.make("job-young1", 1)
        self.make("job-old001", 30)
        report = sweep(self.ws, lambda j: None, now=self.now)
        self.assertEqual(report.removed, ["job-old001"])
        self.assertEqual(report.kept, ["job-young1"])

    def test_in_flight_job_is_kept_failed_old_job_removed(self):
        self.make("job-live01", 1)
        self.make("job-fail01", 30)
        jobs = {"job-live01": job("job-live01"), "job-fail01": job("job-fail01", s.FAILED)}
        marks = []
        report = sweep(self.ws, jobs.get, lambda j, r: marks.append((j, r)), now=self.now)
        self.assertEqual((report.removed, report.kept), (["job-fail01"], ["job-live01"]))
        self.assertEqual(marks, [("job-fail01", "Expired")])

    def test_verified_or_completed_leftovers_removed_at_once(self):
        self.make("job-done01", 0)
        self.make("job-ver001", 0)
        jobs = {"job-done01": job("job-done01", s.COMPLETED, True), "job-ver001": job("job-ver001", s.METADATA_COMMIT, True)}
        self.assertEqual(sorted(sweep(self.ws, jobs.get, now=self.now).removed), ["job-done01", "job-ver001"])

    def test_nothing_outside_the_scratch_root_is_touched(self):
        bystander = Path(self.tmp.name) / "important.txt"
        bystander.write_text("x")
        stray = self.root / "not a job id"
        self.make("job-old001", 30)
        stray.mkdir()
        (self.root / "loose-file.txt").write_text("x")
        sweep(self.ws, lambda j: None, now=self.now)
        self.assertTrue(bystander.exists() and stray.exists() and (self.root / "loose-file.txt").exists())

    def test_one_bad_directory_does_not_stop_the_sweep(self):
        self.make("job-bad001", 30)
        self.make("job-old001", 30)

        def lookup(job_id):
            if job_id == "job-bad001":
                raise RuntimeError("db down")
            return None
        report = sweep(self.ws, lookup, now=self.now)
        self.assertEqual(report.removed, ["job-old001"])
        self.assertEqual(len(report.errors), 1)

    def test_empty_or_missing_root(self):
        self.assertEqual(sweep(self.ws, lambda j: None).removed, [])


if __name__ == "__main__":
    unittest.main()
