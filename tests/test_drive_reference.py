import unittest

import test_drive_upload as base
from drive_fakes import make_world

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.storage.schema import PURPOSE_IMAGES

DATA, SHA, UploadBase = base.DATA, base.SHA, base.UploadBase


class ReferenceTests(UploadBase):
    def test_reference_and_stream_for_own_file(self):
        file = self.up()
        ref = self.service.get_reference("acme", file.file_id)
        self.assertEqual((ref.file_id, ref.sha256, ref.size), (file.file_id, SHA, len(DATA)))
        self.assertEqual(b"".join(self.service.open_stream("acme", file.file_id)), DATA)

    def test_another_companys_file_id_is_refused(self):
        file = self.up()
        self.drives["beta"].files[file.file_id] = dict(self.drive.files[file.file_id])   # even if Drive showed it
        self.drives["beta"].data[file.file_id] = DATA
        with self.assertRaises(PermissionDenied):
            self.service.get_reference("beta", file.file_id)
        with self.assertRaises(PermissionDenied):
            list(self.service.open_stream("beta", file.file_id))

    def test_untagged_file_is_refused(self):
        foreign = self.drive.add_foreign({})
        with self.assertRaises(PermissionDenied):
            self.service.get_reference("acme", foreign)

    def test_file_tagged_for_other_tenant_refused(self):
        foreign = self.drive.add_foreign({"rsa_tenant": "beta"})
        with self.assertRaises(PermissionDenied):
            self.service.get_reference("acme", foreign)

    def test_missing_and_trashed_files_look_the_same(self):
        file = self.up()
        self.drive.files[file.file_id]["trashed"] = True
        for fid in (file.file_id, "doesnotexist1234"):
            with self.assertRaises(PermissionDenied):
                self.service.get_reference("acme", fid)

    def test_bad_ids_rejected(self):
        for bad in ("", "../x", "a b", None, 5):
            with self.assertRaises(ValidationFailed):
                self.service.get_reference("acme", bad)

    def test_no_tenant_refused(self):
        with self.assertRaises(PermissionDenied):
            self.service.get_reference("", "abcdefghij12")

    def test_unknown_tenant_has_no_connection(self):
        service, *_ = make_world(("acme",))
        self.assertEqual(service.connection_status("ghost"), "missing")
        self.assertIn(PURPOSE_IMAGES, __import__("reckon_sales_agent.storage.schema", fromlist=["x"]).FOLDER_LAYOUT)


if __name__ == "__main__":
    unittest.main()
