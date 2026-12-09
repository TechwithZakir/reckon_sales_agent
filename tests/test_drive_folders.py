import unittest

from drive_fakes import make_world

from reckon_sales_agent.contracts.errors import StorageNotConnected, ValidationFailed
from reckon_sales_agent.storage.schema import FOLDER_LAYOUT, PURPOSE_IMAGES, PURPOSE_ROOT


class FolderTests(unittest.TestCase):
    def setUp(self):
        self.service, self.conn, self.folders, self.drives, _ = make_world(("acme", "beta"))
        self.service.select_root("acme")

    def test_blueprint_structure_created_lazily_under_root(self):
        ref = self.service.ensure_folder("acme", PURPOSE_IMAGES, "Campaign-001")
        drive = self.drives["acme"]
        names = sorted(m["name"] for m in drive.files.values())
        self.assertEqual(names, ["Campaign-001", "Campaigns", "Generated Images", "Media Studio", "Reckon Sales Agent"])
        chain, node = [], drive.files[ref.folder_id]
        while node["parents"]:
            chain.append(node["name"])
            node = drive.files[node["parents"][0]]
        self.assertEqual(chain, ["Generated Images", "Campaign-001", "Campaigns", "Media Studio"])
        self.assertEqual(node["id"], self.conn.rows["acme"].root_folder_id)   # everything is under the chosen root

    def test_rerun_creates_no_duplicates(self):
        first = self.service.ensure_folder("acme", PURPOSE_IMAGES, "Campaign-001")
        count = len(self.drives["acme"].files)
        self.assertEqual(self.service.ensure_folder("acme", PURPOSE_IMAGES, "Campaign-001"), first)
        self.assertEqual(len(self.drives["acme"].files), count)

    def test_interrupted_run_reuses_existing_drive_folder(self):
        first = self.service.ensure_folder("acme", PURPOSE_IMAGES, "Campaign-001")
        self.folders.delete_all("acme")                      # the database lost the rows, Drive kept the folders
        again = self.service.ensure_folder("acme", PURPOSE_IMAGES, "Campaign-001")
        self.assertEqual(again.folder_id, first.folder_id)
        self.assertEqual(len(self.drives["acme"].files), 5)

    def test_deleted_folder_is_recreated_not_trusted(self):
        first = self.service.ensure_folder("acme", PURPOSE_IMAGES, "Campaign-001")
        del self.drives["acme"].files[first.folder_id]
        again = self.service.ensure_folder("acme", PURPOSE_IMAGES, "Campaign-001")
        self.assertNotEqual(again.folder_id, first.folder_id)

    def test_folder_moved_out_of_its_parent_is_not_trusted(self):
        first = self.service.ensure_folder("acme", PURPOSE_IMAGES, "Campaign-001")
        self.drives["acme"].files[first.folder_id]["parents"] = ["elsewhere"]
        self.assertNotEqual(self.service.ensure_folder("acme", PURPOSE_IMAGES, "Campaign-001").folder_id, first.folder_id)

    def test_campaign_folder_needs_a_safe_campaign_id(self):
        for bad in (None, "", "../x", "a/b", "x" * 200):
            with self.assertRaises(ValidationFailed):
                self.service.ensure_folder("acme", PURPOSE_IMAGES, bad)

    def test_unknown_purpose_rejected(self):
        with self.assertRaises(ValidationFailed):
            self.service.ensure_folder("acme", "../etc", None)

    def test_no_root_chosen_asks_to_choose_one(self):
        with self.assertRaises(StorageNotConnected) as ctx:
            self.service.ensure_folder("beta", "brand_assets", None)
        self.assertEqual(ctx.exception.code, "choose_folder")

    def test_deleted_root_asks_to_choose_again(self):
        del self.drives["acme"].files[self.conn.rows["acme"].root_folder_id]
        with self.assertRaises(StorageNotConnected) as ctx:
            self.service.ensure_folder("acme", "brand_assets", None)
        self.assertEqual(ctx.exception.code, "choose_folder")

    def test_wrong_root_rejected(self):
        drive = self.drives["acme"]
        file_id = drive.add_foreign()
        with self.assertRaises(ValidationFailed):
            self.service.select_root("acme", file_id)          # a file, not a folder
        with self.assertRaises(ValidationFailed):
            self.service.select_root("acme", "doesnotexist123")  # not visible to this connection
        with self.assertRaises(ValidationFailed):
            self.service.select_root("acme", "../../x")

    def test_changing_root_forgets_old_tree(self):
        self.service.ensure_folder("acme", PURPOSE_IMAGES, "Campaign-001")
        self.service.select_root("acme")                       # new root
        self.assertEqual([k for k in self.folders.rows if k[0] == "acme"], [])

    def test_root_purpose_returns_root(self):
        ref = self.service.ensure_folder("acme", PURPOSE_ROOT, None)
        self.assertEqual(ref.folder_id, self.conn.rows["acme"].root_folder_id)

    def test_layout_parents_exist(self):
        for purpose, (_name, parent) in FOLDER_LAYOUT.items():
            self.assertTrue(parent == PURPOSE_ROOT or parent in FOLDER_LAYOUT, purpose)


if __name__ == "__main__":
    unittest.main()
