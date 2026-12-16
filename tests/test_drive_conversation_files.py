"""Support-desk files in Drive: the folder, upload from bytes (temporary file removed), trash on erase."""
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from drive_fakes import make_world

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.storage import service as storage
from reckon_sales_agent.storage.schema import FOLDER_LAYOUT, PURPOSE_CONVERSATIONS, PURPOSE_ROOT
from reckon_sales_agent.storage.workspace import WorkspaceManager

DATA = b"%PDF-1.4 a customer file " * 20


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.service, self.conn, self.folders, self.drives, self.clock = make_world(("acme", "beta"))
        self.service.select_root("acme")
        self.service.select_root("beta")
        self.workspaces = WorkspaceManager(self.tmp.name)
        fake = SimpleNamespace(workspace_manager=lambda: self.workspaces, build_service=lambda: self.service)
        patcher = mock.patch.dict(sys.modules, {"reckon_sales_agent.storage.frappe_adapters": fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        import reckon_sales_agent.storage as pkg
        self._old = getattr(pkg, "frappe_adapters", None)
        pkg.frappe_adapters = fake
        self.addCleanup(lambda: setattr(pkg, "frappe_adapters", self._old) if self._old else delattr(pkg, "frappe_adapters"))


class Files(Base):
    def test_the_folder_sits_under_the_company_root(self):
        self.assertEqual(FOLDER_LAYOUT[PURPOSE_CONVERSATIONS], ("Conversation Files", PURPOSE_ROOT))

    def test_bytes_go_to_drive_and_the_temporary_file_is_removed(self):
        ref = storage.upload_inbound_attachment("acme", "../../my invoice.pdf", "application/pdf", DATA)
        self.assertEqual((ref.size, ref.mime, ref.name, ref.scan_state), (len(DATA), "application/pdf", "my invoice.pdf", "Skipped"))
        self.assertEqual(self.drives["acme"].data[ref.drive_file_id], DATA)
        self.assertEqual(self.workspaces.list_job_ids(), [])
        folder = self.service.ensure_folder("acme", PURPOSE_CONVERSATIONS)
        self.assertIn(folder.folder_id, self.drives["acme"].files[ref.drive_file_id]["parents"])

    def test_the_same_bytes_twice_make_one_file(self):
        first = storage.upload_inbound_attachment("acme", "a.pdf", "application/pdf", DATA)
        second = storage.upload_inbound_attachment("acme", "a.pdf", "application/pdf", DATA)
        self.assertEqual(first.drive_file_id, second.drive_file_id)

    def test_an_empty_file_is_refused_and_odd_names_are_made_safe(self):
        with self.assertRaises(ValidationFailed):
            storage.upload_inbound_attachment("acme", "a.pdf", "application/pdf", b"")
        ref = storage.upload_inbound_attachment("acme", "-$$.pdf", "application/pdf", DATA)
        self.assertTrue(ref.name[0].isalnum())

    def test_trash_removes_the_companys_file_and_refuses_another_companys(self):
        ref = storage.upload_inbound_attachment("acme", "a.pdf", "application/pdf", DATA)
        other = self.drives["acme"].add_foreign({"rsa_tenant": "beta"})
        with self.assertRaises(PermissionDenied):
            storage.trash_file("acme", other)
        self.assertFalse(self.drives["acme"].files[other].get("trashed"))
        self.assertTrue(storage.trash_file("acme", ref.drive_file_id))
        self.assertTrue(self.drives["acme"].files[ref.drive_file_id].get("trashed"))
        self.assertTrue(storage.trash_file("acme", ref.drive_file_id))   # already gone counts as done

    def test_a_saved_file_is_read_back_end_to_end_and_only_by_its_own_company(self):
        """Inbound upload -> Drive -> the reader the download endpoint uses (``messages.read_file``) and the channel fallback."""
        from reckon_sales_agent.conversations import messages
        from reckon_sales_agent.storage import conversation_files

        ref = storage.upload_inbound_attachment("acme", "a.pdf", "application/pdf", DATA)
        self.assertEqual(messages.read_file("acme", ref.drive_file_id), DATA)
        self.assertEqual(b"".join(conversation_files.open_attachment("acme", ref.drive_file_id, service=self.service)), DATA)
        for read in (lambda: messages.read_file("beta", ref.drive_file_id),
                     lambda: messages.read_file("acme", "no-such-file")):
            with self.assertRaises(Exception) as caught:  # noqa: B017 - the exact class is the Drive layer's choice
                read()
            self.assertNotIn(DATA.decode("latin-1")[:10], str(caught.exception))
        storage.trash_file("acme", ref.drive_file_id)
        with self.assertRaises(Exception):  # noqa: B017
            messages.read_file("acme", ref.drive_file_id)


if __name__ == "__main__":
    unittest.main()
