import unittest

from canva_world import new_world

from reckon_sales_agent.contracts.canva import CanvaSettings
from reckon_sales_agent.contracts.errors import (
    PermissionDenied,
    StorageUploadFailed,
    ValidationFailed,
)
from reckon_sales_agent.providers.canva import CanvaRateLimited
from reckon_sales_agent.providers.canva_fake import tiny_mp4, tiny_png

USER, MGR = "usr@acme", "mgr@acme"


class ExportBase(unittest.TestCase):
    def build(self, **kw):
        self.w = new_world(self, **kw)
        self.svc = self.w.service
        self.asset, self.rev = self.w.seed_revision("acme")
        self.design = self.svc.edit_in_canva("acme", USER, self.asset, self.rev).name

    def drive_files(self):
        return [m for m in self.w.drives["acme"].files.values() if m["mimeType"] == "image/png"]


class BringBackTests(ExportBase):
    def setUp(self):
        self.build()

    def test_png_becomes_a_new_pending_revision_and_original_is_untouched(self):
        before = dict(self.w.repo.revs[(self.asset, 1)])
        out = self.svc.bring_back("acme", USER, self.design)
        self.assertEqual((out["status"], out["revision"], out["approval_status"]), ("exported", 2, "pending_approval"))
        self.assertEqual(self.w.repo.revs[(self.asset, 1)], before)                       # original untouched
        new = self.w.repo.revs[(self.asset, 2)]
        self.assertEqual((new["approval_status"], new["canva_design"], new["provider"], new["created_by_user"]),
                         ("pending_approval", self.design, "canva", USER))
        self.assertNotEqual(new["drive_file_id"], before["drive_file_id"])
        self.assertIn(new["drive_file_id"], self.w.drives["acme"].files)                  # really in the Company's Drive
        self.assertEqual(self.w.designs.rows[self.design]["status"], "exported")
        self.assertEqual(self.w.designs.rows[self.design]["exported_revision"], 2)
        self.assertEqual(self.w.workspaces.list_job_ids(), [])                            # cleanup
        self.assertEqual(self.w.repo.violations, [])

    def test_file_lands_in_the_canva_designs_folder_of_the_campaign(self):
        self.svc.bring_back("acme", USER, self.design)
        meta = self.w.drives["acme"].files[self.w.repo.revs[(self.asset, 2)]["drive_file_id"]]
        self.assertEqual(self.w.drives["acme"].files[meta["parents"][0]]["name"], "Canva Designs")

    def test_second_export_gets_the_next_number_never_overwrites(self):
        self.svc.bring_back("acme", USER, self.design)
        self.w.canva.export_bytes["png"] = tiny_png(400, 400, (200, 10, 10))
        out = self.svc.bring_back("acme", USER, self.design)
        self.assertEqual(out["revision"], 3)
        self.assertEqual(len(self.w.repo.revisions(self.asset)), 3)

    def test_jpg_expected_type_must_match_the_content(self):
        out = self.svc.bring_back("acme", USER, self.design, "jpg")                      # fake serves a PNG for jpg
        self.assertEqual(out["status"], "failed")
        self.assertNotIn((self.asset, 2), self.w.repo.revs)
        self.assertEqual(len(self.drive_files()), 1)                                      # nothing new in Drive
        self.assertEqual(self.w.workspaces.list_job_ids(), [])

    def test_garbage_bytes_are_refused_by_content_not_by_name_or_header(self):
        self.w.canva.export_bytes["png"] = b"<html>not an image</html>" * 10
        out = self.svc.bring_back("acme", USER, self.design)
        self.assertEqual(out["status"], "failed")
        self.assertIn("not the picture type", out["message"])
        self.assertEqual(self.w.designs.rows[self.design]["status"], "failed")
        self.assertNotIn((self.asset, 2), self.w.repo.revs)

    def test_size_cap(self):
        self.build_small()
        out = self.svc.bring_back("acme", USER, self.design)
        self.assertEqual(out["status"], "failed")
        self.assertNotIn((self.asset, 2), self.w.repo.revs)

    def build_small(self):
        self.w.deps.settings = CanvaSettings(max_download_bytes=40)

    def test_tiny_picture_is_stored_as_draft_that_cannot_be_approved(self):
        self.w.canva.export_bytes["png"] = tiny_png(16, 16)
        out = self.svc.bring_back("acme", USER, self.design)
        self.assertEqual((out["status"], out["approval_status"], out["quality_status"]), ("exported", "draft", "failed"))
        self.assertTrue(out["quality_notes"])

    def test_license_required_gives_a_plain_message_and_status_failed(self):
        self.w.canva.export_error = "license_required"
        out = self.svc.bring_back("acme", USER, self.design)
        self.assertEqual(out["status"], "failed")
        self.assertIn("licence", out["message"])
        self.assertEqual(self.w.designs.rows[self.design]["last_error"], out["message"])
        self.assertEqual(self.w.designs.rows[self.design]["status"], "failed")

    def test_drive_failure_keeps_a_plain_message_and_cleans_up(self):
        self.w.drives["acme"].fail_upload = [StorageUploadFailed("x", "d", code="retry_later")] * 20
        out = self.svc.bring_back("acme", USER, self.design)
        self.assertEqual(out["status"], "failed")
        self.assertIn("original picture was not changed", out["message"])
        self.assertNotIn((self.asset, 2), self.w.repo.revs)
        self.assertEqual(self.w.workspaces.list_job_ids(), [])
        self.w.drives["acme"].fail_upload = []
        again = self.svc.bring_back("acme", USER, self.design)                            # retry works
        self.assertEqual((again["status"], again["revision"]), ("exported", 2))

    def test_failed_design_can_be_exported_again(self):
        self.w.canva.export_error = "internal_failure"
        self.assertEqual(self.svc.bring_back("acme", USER, self.design)["status"], "failed")
        self.assertEqual(self.svc.bring_back("acme", USER, self.design)["status"], "exported")

    def test_rejects_unknown_format_and_mp4_for_pictures(self):
        for fmt in ("pdf", "mp4", "gif"):
            with self.assertRaises(ValidationFailed):
                self.svc.bring_back("acme", USER, self.design, fmt)

    def test_cross_tenant_denied(self):
        with self.assertRaises(PermissionDenied):
            self.svc.bring_back("beta", "usr@beta", self.design)
        with self.assertRaises(PermissionDenied):
            self.svc.bring_back("acme", "usr@beta", self.design)
        self.assertEqual([c for c in self.w.canva.calls if c[0] == "start_export"], [])

    def test_rate_limit_on_start_is_typed(self):
        self.w.canva.fail_next["start_export"] = [CanvaRateLimited("busy", "429", 30)]
        with self.assertRaises(CanvaRateLimited):
            self.svc.bring_back("acme", USER, self.design)
        self.assertEqual(self.w.designs.rows[self.design]["status"], "open")

    def test_signed_url_and_token_are_not_stored(self):
        self.svc.bring_back("acme", USER, self.design)
        blob = str(self.w.designs.rows) + str(self.w.repo.revs)
        self.assertNotIn("export-download", blob)
        self.assertNotIn("access-0", blob)


class SlowExportTests(ExportBase):
    def setUp(self):
        self.build(polls_before_ready=10, poll_seconds=3.0)

    def test_still_running_returns_in_progress_and_worker_finishes_once(self):
        out = self.svc.bring_back("acme", USER, self.design)
        self.assertEqual(out["status"], "in_progress")
        self.assertEqual(self.w.queue2, [(self.design, "export")])
        again = self.svc.bring_back("acme", USER, self.design)                            # no second Canva job
        self.assertEqual(len([c for c in self.w.canva.calls if c[0] == "start_export"]), 1)
        self.assertEqual(again["status"], "in_progress")
        done = self.svc.complete_export(self.design)
        self.assertEqual((done["status"], done["revision"]), ("exported", 2))
        self.assertEqual(self.svc.complete_export(self.design)["status"], "skipped")        # duplicate run: nothing
        self.assertEqual(len(self.w.repo.revisions(self.asset)), 2)

    def test_worker_revalidates_permission_and_connection(self):
        self.svc.bring_back("acme", USER, self.design)
        del self.w.checks.users[USER]
        out = self.svc.complete_export(self.design)
        self.assertEqual(out["status"], "failed")
        self.assertEqual(len(self.w.repo.revisions(self.asset)), 1)
        self.assertEqual(len([c for c in self.w.canva.calls if c[0] == "download"]), 0)

    def test_worker_stops_when_connection_needs_reconnect(self):
        self.svc.bring_back("acme", USER, self.design)
        self.w.conns.rows["acme"].state = "needs_reconnect"
        out = self.svc.complete_export(self.design)
        self.assertEqual(out["status"], "failed")
        self.assertIn("connected again", out["message"])

    def test_rate_limit_while_polling_keeps_the_export_running(self):
        self.w.canva.fail_next["get_export"] = [CanvaRateLimited("busy", "429", 10)]
        out = self.svc.bring_back("acme", USER, self.design)
        self.assertEqual(out["status"], "in_progress")
        self.assertEqual(self.w.designs.rows[self.design]["status"], "exporting")

    def test_sweep_requeues_stuck_and_fails_expired_exports(self):
        self.svc.bring_back("acme", USER, self.design)
        self.w.queue2.clear()
        self.w.cclock.now += 400
        self.assertEqual(self.svc.sweep(), {"requeued": 1, "failed": 0})
        self.assertEqual(self.w.queue2, [(self.design, "export")])
        self.w.cclock.now += 24 * 3600
        self.assertEqual(self.svc.sweep(), {"requeued": 0, "failed": 1})
        self.assertEqual(self.w.designs.rows[self.design]["status"], "failed")


class VideoTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(self)
        self.asset, self.rev = self.w.seed_revision("acme", asset_type="video", mime="video/mp4", data=tiny_mp4())
        # a design for the video asset (made elsewhere): Canva cannot start one from a video asset
        self.design = self.w.designs.create({"company": "acme", "source_asset": self.asset, "source_revision": 1,
                                             "canva_design_id": "dX", "status": "open", "created_by": USER})
        self.w.canva.designs["dX"] = {"title": "t", "asset": "", "version": 1}

    def test_mp4_for_video_assets_only(self):
        out = self.w.service.bring_back("acme", USER, self.design, "mp4")
        self.assertEqual((out["status"], out["quality_status"]), ("exported", "needs_attention"))
        new = self.w.repo.revs[(self.asset, 2)]
        self.assertEqual((new["mime_type"], new["approval_status"]), ("video/mp4", "pending_approval"))
        with self.assertRaises(ValidationFailed):
            self.w.service.bring_back("acme", USER, self.design, "png")

    def test_fake_bytes_that_are_not_mp4_are_refused(self):
        self.w.canva.export_bytes["mp4"] = b"MZ" + b"\x00" * 100
        self.assertEqual(self.w.service.bring_back("acme", USER, self.design, "mp4")["status"], "failed")
        self.assertNotIn((self.asset, 2), self.w.repo.revs)


class ApprovalOfCanvaVersionTests(ExportBase):
    def setUp(self):
        self.build()
        from reckon_sales_agent.media.service import MediaStudioService
        self.media = MediaStudioService(self.w.repo, self.w.checks, self.w.budget, self.w.storage, self.w.workspaces,
                                        self.w.providers, self.w.service.deps.media and __import__(
                                            "reckon_sales_agent.media.skills", fromlist=["SkillRegistry"]).SkillRegistry(),
                                        lambda job, kind: None, now=lambda: 1_800_000_000.0)
        self.svc.bring_back("acme", USER, self.design)

    def test_manager_approves_and_the_asset_points_at_the_new_file(self):
        view = self.media.decide_approval("acme", MGR, self.asset, 2, "approve", "ok")
        new = self.w.repo.revs[(self.asset, 2)]
        self.assertEqual((new["approval_status"], new["approved_by"]), ("approved", MGR))
        self.assertEqual((view.revision, view.drive_file_id), (2, new["drive_file_id"]))
        self.assertEqual(self.w.repo.revs[(self.asset, 1)]["approval_status"], "approved")

    def test_user_cannot_approve_and_reject_keeps_the_original(self):
        with self.assertRaises(PermissionDenied):
            self.media.decide_approval("acme", USER, self.asset, 2, "approve")
        self.media.decide_approval("acme", MGR, self.asset, 2, "reject")
        self.assertEqual(self.w.repo.revs[(self.asset, 2)]["approval_status"], "rejected")
        self.assertEqual(self.w.repo.assets[self.asset]["drive_file_id"], self.w.repo.revs[(self.asset, 1)]["drive_file_id"])

    def test_other_company_manager_cannot_decide(self):
        with self.assertRaises(PermissionDenied):
            self.media.decide_approval("beta", "mgr@beta", self.asset, 2, "approve")


if __name__ == "__main__":
    unittest.main()
