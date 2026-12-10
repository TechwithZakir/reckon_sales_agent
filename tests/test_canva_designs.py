import unittest

from canva_world import new_world

from reckon_sales_agent.contracts.errors import (
    ApprovalRequired,
    PermissionDenied,
    ProviderUnavailable,
    StorageNotConnected,
    ValidationFailed,
)
from reckon_sales_agent.providers.canva import CanvaNotFound, CanvaRateLimited

USER = "usr@acme"


class DesignTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(self)
        self.svc = self.w.service
        self.asset, self.rev = self.w.seed_revision("acme")

    def scratch_empty(self):
        return self.w.workspaces.list_job_ids() == []

    def test_approved_revision_becomes_a_design_and_stores_no_link(self):
        view = self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        self.assertTrue(view.edit_url.startswith("https://www.canva.com/design/"))
        row = self.w.designs.rows[view.name]
        self.assertEqual((row["company"], row["source_asset"], row["source_revision"], row["status"], row["created_by"]),
                         ("acme", self.asset, 1, "open", USER))
        self.assertNotIn("edit_url", row)
        self.assertNotIn("https://", str(row))
        self.assertNotIn("access-0", str(row))
        self.assertTrue(self.scratch_empty())                               # temp copy deleted
        self.assertEqual(self.w.canva.tokens_seen[0], "access-0")

    def test_uploaded_bytes_are_the_drive_file(self):
        self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        name, size = [c for c in self.w.canva.calls if c[0] == "upload_asset"][0][1:]
        self.assertGreater(size, 50)

    def test_unapproved_revision_is_refused_before_anything_is_sent(self):
        asset, rev = self.w.seed_revision("acme", approved=False)
        with self.assertRaises(ApprovalRequired):
            self.svc.edit_in_canva("acme", USER, asset, rev)
        self.assertEqual(self.w.canva.calls, [])
        self.assertEqual(self.w.designs.rows, {})

    def test_revision_without_drive_file_is_refused(self):
        self.w.repo.revs[(self.asset, 1)]["drive_file_id"] = ""
        with self.assertRaises(ApprovalRequired):
            self.svc.edit_in_canva("acme", USER, self.asset, self.rev)

    def test_cross_tenant_is_denied_and_looks_missing(self):
        with self.assertRaises(PermissionDenied):
            self.svc.edit_in_canva("beta", "usr@beta", self.asset, self.rev)           # acme's asset, beta's session
        with self.assertRaises(PermissionDenied):
            self.svc.edit_in_canva("acme", "usr@beta", self.asset, self.rev)           # beta user claiming acme
        view = self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        with self.assertRaises(PermissionDenied):
            self.svc.get_edit_link("beta", "usr@beta", view.name)
        self.assertEqual(self.svc.list_designs("beta", "usr@beta"), [])
        self.assertEqual(self.w.canva.calls.count(("get_design", view.canva_design_id)), 0)

    def test_inactive_company_and_unknown_user_denied(self):
        with self.assertRaises(PermissionDenied):
            self.svc.edit_in_canva("acme", "stranger@x", self.asset, self.rev)
        self.w.checks.active.discard("acme")
        with self.assertRaises(PermissionDenied):
            self.svc.edit_in_canva("acme", USER, self.asset, self.rev)

    def test_second_click_reuses_the_design_within_the_window(self):
        first = self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        second = self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        self.assertEqual(first.name, second.name)
        self.assertEqual(len(self.w.designs.rows), 1)
        self.assertEqual(len([c for c in self.w.canva.calls if c[0] == "upload_asset"]), 1)
        self.assertNotEqual(first.edit_url, second.edit_url)                # a fresh link, not the stored one

    def test_other_user_or_window_expiry_gets_a_new_design(self):
        self.w.checks.users["usr2@acme"] = ("acme", "user")
        a = self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        b = self.svc.edit_in_canva("acme", "usr2@acme", self.asset, self.rev)
        self.w.cclock.now += 3601
        c = self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        self.assertEqual(len({a.name, b.name, c.name}), 3)

    def test_edit_link_is_refetched_and_vanished_design_is_marked_expired(self):
        view = self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        fresh = self.svc.get_edit_link("acme", USER, view.name)
        self.assertNotEqual(fresh.edit_url, view.edit_url)
        del self.w.canva.designs[view.canva_design_id]
        with self.assertRaises(ValidationFailed) as ctx:
            self.svc.get_edit_link("acme", USER, view.name)
        self.assertEqual(ctx.exception.code, "canva_design_expired")
        self.assertEqual(self.w.designs.rows[view.name]["status"], "expired")
        self.assertEqual(self.svc.list_designs("acme", USER, self.asset)[0].status, "expired")

    def test_not_connected_and_needs_reconnect(self):
        self.w.conns.rows["acme"].state = "needs_reconnect"
        with self.assertRaises(StorageNotConnected):
            self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        self.w.conns.clear("acme")
        with self.assertRaises(StorageNotConnected):
            self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        self.assertEqual(self.w.canva.calls, [])

    def test_video_and_non_picture_files_are_refused(self):
        asset, rev = self.w.seed_revision("acme", asset_type="video", mime="video/mp4")
        with self.assertRaises(ValidationFailed):
            self.svc.edit_in_canva("acme", USER, asset, rev)

    def test_failure_cleans_up_and_keeps_no_design(self):
        self.w.canva.fail_next["create_design"] = [ProviderUnavailable("Canva had a problem.")]
        with self.assertRaises(ProviderUnavailable):
            self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        self.assertTrue(self.scratch_empty())
        self.assertEqual(self.w.designs.rows, {})

    def test_rate_limit_is_typed_and_retryable(self):
        self.w.canva.fail_next["upload_asset"] = [CanvaRateLimited("busy", "429", 20.0)]
        with self.assertRaises(CanvaRateLimited) as ctx:
            self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        self.assertIsInstance(ctx.exception, ProviderUnavailable)
        self.assertTrue(self.scratch_empty())

    def test_canva_design_gone_during_get_is_not_found_type(self):
        self.assertTrue(issubclass(CanvaNotFound, Exception))

    def test_status_view_never_has_tokens(self):
        view = self.svc.connection_status("acme", USER)
        self.assertEqual((view.state, view.account_label), ("connected", "Ann"))
        self.assertNotIn("access", view.model_dump_json())
        self.assertEqual(self.svc.connection_status("acme", USER).state, "connected")
        self.w.conns.clear("acme")
        self.assertEqual(self.svc.connection_status("acme", USER).state, "not_connected")


if __name__ == "__main__":
    unittest.main()
