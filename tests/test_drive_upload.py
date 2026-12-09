import hashlib
import os
import tempfile
import unittest

from drive_fakes import FakeHttpError, make_world

from reckon_sales_agent.contracts.errors import (
    PermissionDenied,
    StorageUploadFailed,
    ValidationFailed,
)
from reckon_sales_agent.storage.schema import PURPOSE_IMAGES, DriveRef

DATA = b"generated image bytes " * 50
SHA = hashlib.sha256(DATA).hexdigest()


class UploadBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "image.png")
        with open(self.path, "wb") as handle:
            handle.write(DATA)
        self.service, self.conn, self.folders, self.drives, self.clock = make_world(("acme", "beta"))
        self.service.select_root("acme")
        self.service.select_root("beta")
        self.folder = self.service.ensure_folder("acme", PURPOSE_IMAGES, "C1")
        self.drive = self.drives["acme"]

    def up(self, key="job-1-rev-1", **kw):
        args = dict(tenant_id="acme", local_path=self.path, folder=self.folder, idempotency_key=key,
                    mime="image/png", sha256=SHA)
        args.update(kw)
        return self.service.upload(**args)


class UploadTests(UploadBase):
    def test_upload_returns_verified_file(self):
        result = self.up()
        self.assertTrue(result.verified)
        self.assertEqual((result.sha256, result.size, result.folder_id), (SHA, len(DATA), self.folder.folder_id))
        self.assertEqual(self.drive.data[result.file_id], DATA)

    def test_idempotent_retry_creates_one_file(self):
        first, second = self.up(), self.up()
        self.assertEqual(first.file_id, second.file_id)
        self.assertEqual(self.drive.upload_calls, 1)

    def test_retry_after_transient_failure_creates_one_file(self):
        self.drive.fail_upload = [FakeHttpError(503), FakeHttpError(500)]
        result = self.up()
        self.assertEqual(self.drive.upload_calls, 3)
        files = [m for m in self.drive.files.values() if m.get("appProperties", {}).get("rsa_idem")]
        self.assertEqual([f["id"] for f in files], [result.file_id])

    def test_crash_after_upload_before_verification_reuses_the_file(self):
        self.drive.fail_download = [FakeHttpError(503)] * 10          # verification keeps failing
        with self.assertRaises(StorageUploadFailed):
            self.up()
        self.drive.fail_download = []
        result = self.up()                                           # a later retry finds the same file
        self.assertEqual(self.drive.upload_calls, 1)
        self.assertTrue(result.verified)

    def test_different_keys_make_different_files(self):
        self.assertNotEqual(self.up("job-1-rev-1").file_id, self.up("job-1-rev-2").file_id)

    def test_verification_failure_raises_and_trashes_bad_copy_then_retry_makes_a_good_one(self):
        self.drive.corrupt = True
        with self.assertRaises(StorageUploadFailed):
            self.up()
        bad = self.drive.trashed_ids[0]
        self.drive.corrupt = False
        good = self.up()
        self.assertNotEqual(good.file_id, bad)
        self.assertEqual(self.drive.upload_calls, 2)

    def test_verification_failure_leaves_the_temp_file(self):
        self.drive.corrupt = True
        with self.assertRaises(StorageUploadFailed):
            self.up()
        self.assertTrue(os.path.exists(self.path))

    def test_local_checksum_mismatch_rejected_before_upload(self):
        with self.assertRaises(ValidationFailed) as ctx:
            self.up(sha256="0" * 64)
        self.assertEqual(ctx.exception.code, "checksum_mismatch")
        self.assertEqual(self.drive.upload_calls, 0)

    def test_bad_inputs_rejected(self):
        for kw in ({"idempotency_key": "x"}, {"sha256": "zz"}, {"mime": "png"}, {"local_path": self.tmp.name},
                   {"local_path": os.path.join(self.tmp.name, "missing.png")}):
            with self.assertRaises(ValidationFailed):
                self.up(**kw)

    def test_symlink_source_rejected(self):
        link = os.path.join(self.tmp.name, "link.png")
        try:
            os.symlink(self.path, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        with self.assertRaises(ValidationFailed):
            self.up(local_path=link)

    def test_quota_error_is_plain_and_not_retried(self):
        self.drive.fail_upload = [FakeHttpError(403, "storageQuotaExceeded")]
        with self.assertRaises(ValidationFailed) as ctx:
            self.up()
        self.assertEqual(ctx.exception.code, "free_space")
        self.assertEqual(self.drive.upload_calls, 1)
        self.assertNotIn("403", ctx.exception.message_for_user)

    def test_rate_limit_retries_then_succeeds(self):
        self.drive.fail_upload = [FakeHttpError(429, "rateLimitExceeded")]
        self.assertTrue(self.up().verified)

    def test_folder_of_another_company_refused(self):
        foreign = self.service.ensure_folder("beta", PURPOSE_IMAGES, "C1")
        with self.assertRaises(PermissionDenied):
            self.up(folder=foreign)
        with self.assertRaises(PermissionDenied):
            self.up(folder=DriveRef("fabricated1234"))
        self.assertEqual(self.drive.upload_calls, 0)

    def test_upload_never_changes_sharing(self):
        self.up()
        self.assertFalse(hasattr(self.drive, "permissions_created"))
        for meta in self.drive.files.values():
            self.assertNotIn("permissions", meta)


if __name__ == "__main__":
    unittest.main()
