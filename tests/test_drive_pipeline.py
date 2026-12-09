import hashlib
import tempfile
import unittest
from pathlib import Path

from drive_fakes import FakeHttpError, MemJobs, make_world

from reckon_sales_agent.contracts.errors import PermissionDenied
from reckon_sales_agent.storage import schema as s
from reckon_sales_agent.storage.pipeline import MAX_ATTEMPTS, complete_guard, run_drive_stages
from reckon_sales_agent.storage.workspace import WorkspaceManager

DATA = b"video bytes " * 30


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = WorkspaceManager(Path(self.tmp.name) / "scratch")
        self.service, self.conn, _f, self.drives, _c = make_world(("acme", "beta"))
        self.service.select_root("acme")
        self.folder = self.service.ensure_folder("acme", "generated_images", "C1")
        self.ws.write("job-000001", "out.png", [DATA])
        self.store = MemJobs()
        self.store.rows["job-000001"] = s.JobSnapshot(
            name="job-000001", company="acme", status=s.QUALITY_CHECK, idempotency_key="job-000001-r1",
            mime_type="image/png", expected_sha256=hashlib.sha256(DATA).hexdigest(), temp_file="out.png",
            folder_id=self.folder.folder_id)
        self.drive = self.drives["acme"]
        self.committed = []

    def run_job(self, company="acme"):
        return run_drive_stages("job-000001", company, self.store, self.service, self.ws, self.committed.append)

    def test_happy_path_completes_and_cleans_after_verification(self):
        job = self.run_job()
        self.assertEqual(job.status, s.COMPLETED)
        self.assertTrue(job.drive_verified and job.output_drive_file_id)
        self.assertFalse(self.ws.job_dir("job-000001").exists())
        self.assertEqual(self.store.saves, [s.DRIVE_UPLOAD, s.DRIVE_VERIFICATION, s.METADATA_COMMIT,
                                           s.TEMPORARY_FILE_CLEANUP, s.COMPLETED])
        self.assertEqual(len(self.committed), 1)

    def test_verification_failure_keeps_temp_file_and_records_state(self):
        self.drive.corrupt = True
        job = self.run_job()
        self.assertEqual((job.status, job.failed_at_state), (s.FAILED, s.DRIVE_UPLOAD))
        self.assertTrue(self.ws.file_path("job-000001", "out.png").exists())
        self.assertFalse(job.drive_verified)
        self.assertEqual(job.attempts, 1)

    def test_retry_after_failure_resumes_and_makes_one_drive_file(self):
        self.drive.fail_upload = [FakeHttpError(403, "storageQuotaExceeded")]
        self.assertEqual(self.run_job().status, s.FAILED)
        self.assertEqual(self.store.rows["job-000001"].error_code, "free_space")
        job = self.run_job()                                    # the person freed space: same job resumes
        self.assertEqual(job.status, s.COMPLETED)
        uploaded = [m for m in self.drive.files.values() if (m.get("appProperties") or {}).get("rsa_idem")]
        self.assertEqual(len(uploaded), 1)

    def test_crash_after_metadata_commit_is_safe_to_rerun(self):
        def boom(job):
            raise RuntimeError("worker died")
        job = run_drive_stages("job-000001", "acme", self.store, self.service, self.ws, boom)
        self.assertEqual((job.status, job.failed_at_state), (s.FAILED, s.METADATA_COMMIT))
        self.assertTrue(self.ws.file_path("job-000001", "out.png").exists())      # not cleaned before commit
        self.assertEqual(self.run_job().status, s.COMPLETED)
        self.assertEqual(self.drive.upload_calls, 1)

    def test_completed_job_is_idempotent(self):
        self.run_job()
        calls = self.drive.upload_calls
        self.assertEqual(self.run_job().status, s.COMPLETED)
        self.assertEqual(self.drive.upload_calls, calls)

    def test_revoked_token_fails_job_safely_and_keeps_files(self):
        self.conn.rows["acme"].status = "Revoked"
        job = self.run_job()
        self.assertEqual((job.status, job.error_code), (s.FAILED, "reconnect"))
        self.assertTrue(self.ws.file_path("job-000001", "out.png").exists())
        self.assertEqual(self.drive.upload_calls, 0)

    def test_cannot_complete_without_verified_drive_file(self):
        with self.assertRaises(s.InvalidTransition):
            complete_guard(s.JobSnapshot(name="j", company="acme", status=s.DRIVE_VERIFICATION))
        self.assertFalse(s.can_transition(s.QUEUED, s.COMPLETED))

    def test_other_company_cannot_run_the_job(self):
        with self.assertRaises(PermissionDenied):
            self.run_job("beta")
        with self.assertRaises(PermissionDenied):
            run_drive_stages("nope", "acme", self.store, self.service, self.ws)

    def test_attempts_are_bounded(self):
        self.drive.corrupt = True
        for _ in range(MAX_ATTEMPTS + 2):
            job = self.run_job()
        self.assertEqual(job.attempts, MAX_ATTEMPTS)

    def test_error_detail_is_scrubbed(self):
        self.drive.fail_upload = [FakeHttpError(400, "bad token=SECRETVALUE https://x/?sig=SIGNED")]
        job = self.run_job()
        self.assertNotIn("SECRETVALUE", job.extra["error_detail"])
        self.assertNotIn("SIGNED", job.extra["error_detail"])


class StateMachineTests(unittest.TestCase):
    def test_forward_only_and_failed_resumes_where_it_failed(self):
        order = s.STATES[:-1]
        for a, b in zip(order, order[1:], strict=False):
            self.assertTrue(s.can_transition(a, b))
        self.assertFalse(s.can_transition(s.QUEUED, s.QUALITY_CHECK))
        self.assertFalse(s.can_transition(s.DRIVE_UPLOAD, s.QUEUED))
        self.assertTrue(s.can_transition(s.DRIVE_UPLOAD, s.FAILED))
        self.assertTrue(s.can_transition(s.FAILED, s.DRIVE_UPLOAD, s.DRIVE_UPLOAD))
        self.assertFalse(s.can_transition(s.FAILED, s.METADATA_COMMIT, s.DRIVE_UPLOAD))
        self.assertFalse(s.can_transition(s.COMPLETED, s.FAILED))
        self.assertFalse(s.can_transition(s.FAILED, s.FAILED))

    def test_states_match_the_contract(self):
        self.assertEqual(s.STATES, ("QUEUED", "GENERATING", "TEMPORARY_OUTPUT", "QUALITY_CHECK", "DRIVE_UPLOAD",
                                    "DRIVE_VERIFICATION", "METADATA_COMMIT", "TEMPORARY_FILE_CLEANUP", "COMPLETED", "FAILED"))


if __name__ == "__main__":
    unittest.main()
