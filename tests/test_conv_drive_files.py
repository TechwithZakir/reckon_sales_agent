"""Conversation files go to the Company's own Drive only (in-memory Drive, no network)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from drive_fakes import make_world  # noqa: E402

from reckon_sales_agent.conversations.errors import ChannelError  # noqa: E402
from reckon_sales_agent.storage import conversation_files as cf  # noqa: E402
from reckon_sales_agent.storage.workspace import WorkspaceManager  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 200


class DriveFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = WorkspaceManager(Path(self.tmp.name) / "scratch", retention_hours=1)
        self.service, self.conn, self.folders, self.drives, self.clock = make_world(("acme", "beta"))
        self.service.select_root("acme")
        self.service.select_root("beta")

    def up(self, company="acme", name="photo.png", data=PNG):
        return cf.upload_inbound_attachment(company, name, "image/png", data, service=self.service, workspace=self.ws)

    def test_the_file_lands_in_the_companys_drive_and_the_temp_copy_is_gone(self):
        ref = self.up()
        self.assertEqual((ref.name, ref.mime, ref.size), ("photo.png", "image/png", len(PNG)))
        self.assertEqual(sum(1 for d in self.drives["acme"].data.values() if d == PNG), 1)
        self.assertEqual(sum(1 for d in self.drives["beta"].data.values() if d == PNG), 0)
        self.assertEqual(self.ws.list_job_ids(), [])
        self.assertEqual(list(Path(self.tmp.name).rglob("*.png")), [])

    def test_the_same_file_twice_is_saved_once_and_the_folder_is_reused(self):
        a, b = self.up(), self.up()
        self.assertEqual(a.drive_file_id, b.drive_file_id)
        names = [m["name"] for m in self.drives["acme"].files.values()]
        self.assertEqual(names.count(cf.FOLDER_NAME), 1)

    def test_it_can_be_read_back_by_its_own_company_only(self):
        ref = self.up()
        self.assertEqual(b"".join(cf.open_attachment("acme", ref.drive_file_id, service=self.service)), PNG)
        with self.assertRaises(ChannelError) as ctx:
            list(cf.open_attachment("beta", ref.drive_file_id, service=self.service))
        self.assertIn("cannot", ctx.exception.message_for_user)
        with self.assertRaises(ChannelError):
            list(cf.open_attachment("acme", "../etc/passwd", service=self.service))

    def test_odd_names_and_sizes_are_refused_or_cleaned(self):
        ref = self.up(name="../../evil name?.png")
        self.assertNotIn("/", ref.name)
        self.assertNotIn("..", ref.name.replace("..png", ""))
        with self.assertRaises(ChannelError):
            self.up(data=b"")
        with self.assertRaises(ChannelError):
            self.up(data=b"x" * (cf.MAX_BYTES + 1))

    def test_a_company_with_no_drive_gets_a_plain_refusal(self):
        with self.assertRaises(ChannelError) as ctx:
            cf.upload_inbound_attachment("nobody", "a.png", "image/png", PNG, service=self.service, workspace=self.ws)
        self.assertTrue(ctx.exception.message_for_user)
        self.assertEqual(self.ws.list_job_ids(), [])


if __name__ == "__main__":
    unittest.main()
