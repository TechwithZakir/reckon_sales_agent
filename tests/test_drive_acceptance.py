"""Storage acceptance criteria, blueprint 8.7: one test per bullet, plus the Picker server side, revoke handling and
scratch reconciliation after a worker crash (8.6). Everything runs on the in-memory Drive."""

import hashlib
import os
import tempfile
import time
import unittest
from pathlib import Path

from drive_fakes import FakeHttpError, MemJobs, RefreshError, make_world
from media_world import World

from reckon_sales_agent.contracts.errors import (
    PermissionDenied,
    StorageNotConnected,
    ValidationFailed,
)
from reckon_sales_agent.contracts.media import MediaGenerationRequest
from reckon_sales_agent.storage import cleanup
from reckon_sales_agent.storage import schema as s
from reckon_sales_agent.storage.pipeline import run_drive_stages
from reckon_sales_agent.storage.schema import TENANT_PROPERTY, TokenSet
from reckon_sales_agent.storage.workspace import WorkspaceManager

DATA = b"picture bytes " * 40
SHA = hashlib.sha256(DATA).hexdigest()
ROOT = Path(__file__).parents[1] / "reckon_sales_agent"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = WorkspaceManager(Path(self.tmp.name) / "scratch", retention_hours=1)
        self.service, self.conn, self.folders, self.drives, self.clock = make_world(("acme", "beta"))
        self.service.select_root("acme")
        self.service.select_root("beta")
        self.store = MemJobs()

    def job(self, name="job-000001", company="acme", status=s.QUALITY_CHECK, write=True):
        folder = self.service.ensure_folder(company, "generated_images", "C1")
        if write:
            self.ws.write(name, "out.png", [DATA])
        self.store.rows[name] = s.JobSnapshot(name=name, company=company, status=status, idempotency_key=f"{name}-r1",
                                              mime_type="image/png", expected_sha256=SHA, temp_file="out.png",
                                              folder_id=folder.folder_id)
        return self.store.rows[name]

    def drive(self, name="job-000001", company="acme"):
        return run_drive_stages(name, company, self.store, self.service, self.ws, lambda j: None)


class AcceptanceBullets(Base):
    def test_1_no_permanent_customer_media_in_reckon_infrastructure(self):
        """After a finished job the scratch root is empty and the bytes exist only in the customer's Drive."""
        self.job()
        self.assertEqual(self.drive().status, s.COMPLETED)
        self.assertEqual(self.ws.list_job_ids(), [])
        self.assertEqual(list(Path(self.tmp.name).rglob("*.png")), [])
        self.assertEqual(sum(1 for d in self.drives["acme"].data.values() if d == DATA), 1)
        self.assertEqual(sum(1 for d in self.drives["beta"].data.values() if d == DATA), 0)
        # the static scan of the whole code base lives in test_storage_invariants.py (File, buckets, local writes)

    def test_2_drive_ids_are_canonical_names_can_change(self):
        ref = self.service.ensure_folder("acme", "generated_images", "C1")
        self.drives["acme"].files[ref.folder_id]["name"] = "Renamed by the customer"
        again = self.service.ensure_folder("acme", "generated_images", "C1")
        self.assertEqual(again.folder_id, ref.folder_id)                      # found by ID, not by name
        self.job()
        self.assertEqual(self.drive().status, s.COMPLETED)
        self.assertTrue(self.store.rows["job-000001"].output_drive_file_id.startswith("fileid"))

    def test_3_the_drive_connection_is_tenant_specific(self):
        self.job()
        self.drive()
        file_id = self.store.rows["job-000001"].output_drive_file_id
        with self.assertRaises(PermissionDenied):
            self.service.get_reference("beta", file_id)
        with self.assertRaises(PermissionDenied):
            list(self.service.open_stream("beta", file_id))
        self.assertNotEqual(self.conn.rows["acme"].tokens.access_token, self.conn.rows["beta"].tokens.access_token)

    def test_4_oauth_credentials_are_encrypted(self):
        """Tokens are Password fields (encrypted by Frappe), never logged: see test_storage_invariants for the field and
        scope checks. Here: a TokenSet never prints its secrets and errors never carry them."""
        tokens = TokenSet("ya29.secretaccess", "1//secretrefresh", 1.0, (), "me@x.com")
        self.assertNotIn("secret", repr(tokens))
        self.assertNotIn("secret", str(tokens.__dict__.get("account")))
        import json
        from pathlib import Path as P
        doc = json.loads((P(ROOT) / "reckon_sales_agent" / "doctype" / "media_storage_connection"
                          / "media_storage_connection.json").read_text(encoding="utf-8"))
        kinds = {f["fieldname"]: f["fieldtype"] for f in doc["fields"]}
        self.assertEqual((kinds["access_token"], kinds["refresh_token"]), ("Password", "Password"))

    def test_5_upload_retries_are_idempotent(self):
        self.job()
        self.drives["acme"].fail_upload = [FakeHttpError(503) for _ in range(10)]      # Drive is down for a while
        first = self.drive()
        self.assertEqual(first.status, s.FAILED)
        self.drives["acme"].fail_upload = []
        self.assertEqual(self.drive().status, s.COMPLETED)
        self.assertEqual(self.drive().status, s.COMPLETED)                      # again: nothing more happens
        uploaded = [m for m in self.drives["acme"].files.values() if (m.get("appProperties") or {}).get("rsa_idem")]
        self.assertEqual(len(uploaded), 1)

    def test_6_failed_jobs_are_recoverable(self):
        self.job()
        self.drives["acme"].corrupt = True
        failed = self.drive()
        self.assertEqual((failed.status, failed.failed_at_state), (s.FAILED, s.DRIVE_UPLOAD))
        self.assertTrue(self.ws.file_path("job-000001", "out.png").exists())  # nothing lost
        self.drives["acme"].corrupt = False
        self.assertEqual(self.drive().status, s.COMPLETED)

    def test_7_temporary_files_are_cleaned_only_after_drive_confirms(self):
        self.job()
        self.drives["acme"].corrupt = True
        self.drive()
        self.assertTrue(self.ws.job_dir("job-000001").exists())                # unconfirmed: kept
        self.drives["acme"].corrupt = False
        self.drive()
        self.assertFalse(self.ws.job_dir("job-000001").exists())               # confirmed: gone

    def test_8_revoked_oauth_is_handled_safely(self):
        self.job()
        self.service.credentials.mark_revoked("acme", "user revoked access")
        job = self.drive()
        self.assertEqual(job.status, s.FAILED)
        self.assertEqual(job.error_code, "reconnect")
        self.assertTrue(self.ws.file_path("job-000001", "out.png").exists())    # work is kept, not lost
        self.assertEqual(self.service.connection_status("acme"), "revoked")
        self.assertEqual(self.drives["acme"].upload_calls, 0)                    # nothing sent with a dead token
        self.assertEqual(self.service.connection_status("beta"), "connected")    # other tenants unaffected
        self.service.credentials.mark_ok("acme")                                 # the person reconnected
        self.assertEqual(self.drive().status, s.COMPLETED)

    def test_8b_a_grant_revoked_at_google_flips_the_connection_on_next_use(self):
        def refresher(tokens):
            raise RefreshError("invalid_grant")
        service, conn, _f, _d, clock = make_world(("acme",), refresher=refresher)
        service.select_root("acme")
        clock.now += 10_000                                                       # access token is old
        with self.assertRaises(StorageNotConnected):
            service.ensure_folder("acme", "brand_assets", None)
        self.assertEqual(service.connection_status("acme"), "revoked")
        health = service.root_health("acme")
        self.assertEqual((health["connection"], health["root_ok"]), ("revoked", False))
        self.assertIn("connected again", health["next_step"])

    def test_9_customer_permissions_are_respected(self):
        """The app never shares, publishes or changes permissions: the Drive port has no such operation, and a folder
        marked for another company is refused."""
        from reckon_sales_agent.storage.drive_client import DriveApi, GoogleDriveApi
        for api in (DriveApi, GoogleDriveApi):
            names = {n for n in dir(api) if not n.startswith("_")}
            self.assertFalse({n for n in names if "permission" in n.lower() or "share" in n.lower()
                              or "publish" in n.lower()})
        src = (ROOT / "storage" / "drive_client.py").read_text(encoding="utf-8")
        self.assertNotIn("permissions()", src)
        foreign = self.drives["acme"].create_folder("theirs", None, {TENANT_PROPERTY: "beta"})
        with self.assertRaises(PermissionDenied):
            self.service.select_root("acme", foreign["id"])

    def test_10_file_metadata_traces_back_to_the_generation_job(self):
        world = World()
        self.addCleanup(world.cleanup)
        ref = world.service.create_generation("acme", "usr@acme", MediaGenerationRequest(brief="A poster for spring"))
        world.run_queue()
        job = world.repo.jobs[ref.job_id]
        world.service.decide_approval("acme", "mgr@acme", job["asset"], 1, "approve")
        asset = world.repo.assets[job["asset"]]
        revision = world.repo.get_revision(job["asset"], 1)
        job = world.repo.jobs[ref.job_id]
        proc = world.repo.processing.rows[job["processing_job"]]
        self.assertEqual((asset["generation_job"], revision["generation_job"]), (ref.job_id, ref.job_id))
        self.assertEqual(asset["drive_file_id"], revision["drive_file_id"])
        self.assertEqual(proc.output_drive_file_id, asset["drive_file_id"])      # job -> storage job -> Drive file
        self.assertEqual(asset["checksum_sha256"], proc.expected_sha256)
        self.assertEqual(job["trace_id"], ref.trace_id)
        self.assertTrue(world.repo.get_approval(job["asset"], 1)["decided_by"])


class PickerServerSide(Base):
    """drive.file cannot browse Drive: the browser sends the folder ID the person picked, the server verifies it."""

    def pick(self, company="acme", **meta):
        base = {"name": "My brand folder", "appProperties": {}}
        base.update(meta)
        return self.drives[company].create_folder(base["name"], None, base["appProperties"])["id"]

    def test_verify_returns_facts_and_changes_nothing(self):
        folder = self.pick()
        before = dict(self.drives["acme"].files[folder])
        info = self.service.verify_picked_folder("acme", folder)
        self.assertEqual((info["folder_id"], info["name"], info["writable"], info["marked"]),
                         (folder, "My brand folder", True, False))
        self.assertEqual(self.drives["acme"].files[folder], before)
        self.assertEqual(self.conn.rows["acme"].root_folder_name, "Reckon Sales Agent")        # root not changed

    def test_adopting_a_picked_folder_makes_it_the_root_and_builds_the_tree_inside(self):
        old_root = self.conn.rows["acme"].root_folder_id
        self.service.ensure_folder("acme", "generated_images", "C1")
        folder = self.pick()
        ref = self.service.adopt_picked_folder("acme", folder)
        self.assertEqual(ref.folder_id, folder)
        self.assertEqual(self.conn.rows["acme"].root_folder_id, folder)
        self.assertEqual(self.drives["acme"].files[folder]["appProperties"][TENANT_PROPERTY], "acme")
        new = self.service.ensure_folder("acme", "generated_images", "C1")
        self.assertNotEqual(new.folder_id, old_root)
        chain, node = [], self.drives["acme"].files[new.folder_id]
        while node["parents"]:
            chain.append(node["name"])
            node = self.drives["acme"].files[node["parents"][0]]
        self.assertEqual(chain, ["Generated Images", "C1", "Campaigns", "Media Studio"])
        self.assertEqual(node["id"], folder)

    def test_changing_the_root_leaves_the_old_tree_in_drive_untouched(self):
        old = self.service.ensure_folder("acme", "generated_images", "C1")
        count = len(self.drives["acme"].files)
        self.service.adopt_picked_folder("acme", self.pick())
        self.assertIn(old.folder_id, self.drives["acme"].files)
        self.assertFalse(self.drives["acme"].files[old.folder_id].get("trashed"))
        self.assertEqual(len(self.drives["acme"].files), count + 1)              # only the picked folder is new
        self.assertEqual(self.drives["acme"].trashed_ids, [])

    def test_refusals(self):
        for bad in (None, "", "short", "../../etc/passwd", "x" * 300):
            with self.assertRaises(ValidationFailed):
                self.service.verify_picked_folder("acme", bad)
        with self.assertRaises(ValidationFailed) as ctx:                          # not visible to the app (not picked)
            self.service.verify_picked_folder("acme", "doesnotexist1234")
        self.assertEqual(ctx.exception.code, "choose_folder")
        file_id = self.drives["acme"].add_foreign({}, "a file")
        with self.assertRaises(ValidationFailed):
            self.service.verify_picked_folder("acme", file_id)
        trashed = self.pick()
        self.drives["acme"].files[trashed]["trashed"] = True
        with self.assertRaises(ValidationFailed):
            self.service.verify_picked_folder("acme", trashed)
        readonly = self.pick()
        self.drives["acme"].files[readonly]["capabilities"] = {"canAddChildren": False}
        with self.assertRaises(ValidationFailed):
            self.service.verify_picked_folder("acme", readonly)
        other = self.drives["acme"].create_folder("o", None, {TENANT_PROPERTY: "beta"})["id"]
        with self.assertRaises(PermissionDenied):
            self.service.verify_picked_folder("acme", other)
        with self.assertRaises(StorageNotConnected):
            self.service.verify_picked_folder("nobody", self.pick())
        self.assertEqual(self.conn.rows["acme"].root_folder_name, "Reckon Sales Agent")

    def test_a_folder_already_marked_for_this_company_is_accepted_without_rewriting(self):
        folder = self.pick(appProperties={TENANT_PROPERTY: "acme"})
        self.service.adopt_picked_folder("acme", folder)
        self.assertEqual(getattr(self.drives["acme"], "property_writes", 0), 0)

    def test_standard_structure_is_created_once_and_reused(self):
        first = self.service.ensure_standard_structure("acme")
        names = sorted(r.name for r in first)
        self.assertEqual(names, ["Brand Assets", "Campaigns", "Conversation Files", "Media Studio", "Reference Media", "Shared Templates"])
        count = len(self.drives["acme"].files)
        again = self.service.ensure_standard_structure("acme")
        self.assertEqual([r.folder_id for r in again], [r.folder_id for r in first])
        self.assertEqual(len(self.drives["acme"].files), count)
        self.assertEqual(len([m for m in self.drives["acme"].files.values() if m["name"] == "Media Studio"]), 1)
        # purpose folders under a campaign still appear lazily, on first save
        self.assertFalse(any(m["name"] == "Generated Images" for m in self.drives["acme"].files.values()))

    def test_root_health_reports_a_deleted_root_in_plain_words(self):
        del self.drives["acme"].files[self.conn.rows["acme"].root_folder_id]
        health = self.service.root_health("acme")
        self.assertEqual((health["connection"], health["root_ok"]), ("connected", False))
        self.assertIn("Choose a folder", health["next_step"])
        self.assertTrue(self.service.root_health("beta")["root_ok"])


class UsageAndVerification(Base):
    def test_storage_usage_reports_counts_only(self):
        self.assertEqual(self.service.storage_usage("acme"), {"used_bytes": 2048, "limit_bytes": 16106127360})
        self.drives["acme"].quota = {"usage": "10"}                               # unlimited plan: no limit given
        self.assertEqual(self.service.storage_usage("acme"), {"used_bytes": 10, "limit_bytes": None})

    def test_a_healthy_root_records_the_last_verification(self):
        self.assertTrue(self.service.root_health("acme")["root_ok"])
        self.assertEqual(self.conn.verified, ["acme"])
        del self.drives["beta"].files[self.conn.rows["beta"].root_folder_id]
        self.service.root_health("beta")
        self.assertEqual(self.conn.verified, ["acme"])                             # a broken root is not "verified"


class AdoptFileTests(Base):
    def picked(self, company="acme", mime="image/png", size=100, props=None):
        return self.drives[company]._new({"name": "p.png", "mimeType": mime, "parents": ["pf"], "size": str(size),
                                          "appProperties": props or {}}, b"x" * size)["id"]

    def test_marks_the_company_and_returns_facts(self):
        file_id = self.picked()
        picked = self.service.adopt_file("acme", file_id)
        self.assertEqual((picked.file_id, picked.mime, picked.size, picked.folder_id), (file_id, "image/png", 100, "pf"))
        self.assertEqual(self.drives["acme"].files[file_id]["appProperties"][TENANT_PROPERTY], "acme")
        self.service.get_reference("acme", file_id)                              # now passes the tenant check

    def test_refusals(self):
        for kwargs in ({"mime": "application/pdf"}, {"size": 0}, {"size": 9 * 1024 * 1024}):
            with self.assertRaises(ValidationFailed):
                self.service.adopt_file("acme", self.picked(**kwargs))
        with self.assertRaises(PermissionDenied):
            self.service.adopt_file("acme", self.picked(props={TENANT_PROPERTY: "beta"}))
        with self.assertRaises(ValidationFailed):
            self.service.adopt_file("acme", "../nope")
        with self.assertRaises(ValidationFailed):
            self.service.adopt_file("acme", "missingfile12345")


class ScratchReconciliation(Base):
    """Blueprint 8.6: reconcile orphaned temporary files after a worker crash."""

    def age(self, job_id, hours):
        old = time.time() - hours * 3600
        for path in [self.ws.job_dir(job_id), *self.ws.job_dir(job_id).rglob("*")]:
            os.utime(path, (old, old))

    def test_sorts_every_workspace(self):
        self.job("job-orphan1", write=True)
        del self.store.rows["job-orphan1"]                                         # crash lost the record
        self.age("job-orphan1", 3)
        self.job("job-fresh01")                                                    # maybe still running
        self.job("job-verif01")
        self.store.rows["job-verif01"].drive_verified = True                       # Drive confirmed, cleanup was missed
        self.job("job-stuck01", status=s.DRIVE_UPLOAD)                             # worker died mid-upload
        self.age("job-stuck01", 0.5)
        marks = []
        report = cleanup.reconcile_orphans(self.ws, self.store.load, lambda j, why: marks.append((j, why)),
                                           stale_seconds=900)
        self.assertEqual(sorted(report["removed"]), ["job-orphan1", "job-verif01"])
        self.assertIn("job-fresh01", report["kept"])
        self.assertEqual(report["resume"], ["job-stuck01"])                        # kept AND flagged for another run
        self.assertTrue(self.ws.file_path("job-stuck01", "out.png").exists())
        self.assertEqual(report["orphans_removed"], 1)
        self.assertIn(("job-verif01", "Done"), marks)

    def test_a_crashed_job_resumes_from_its_kept_file_and_makes_one_drive_copy(self):
        self.job(status=s.DRIVE_UPLOAD)
        self.age("job-000001", 0.5)
        report = cleanup.reconcile_orphans(self.ws, self.store.load, stale_seconds=900)
        self.assertEqual(report["resume"], ["job-000001"])
        self.assertEqual(self.drive().status, s.COMPLETED)
        self.assertEqual(self.drive().status, s.COMPLETED)
        self.assertEqual(self.drives["acme"].upload_calls, 1)
        self.assertEqual(self.ws.list_job_ids(), [])
        self.assertEqual(cleanup.reconcile_orphans(self.ws, self.store.load)["resume"], [])

    def test_an_unverified_file_is_never_deleted_early(self):
        self.job(status=s.DRIVE_UPLOAD)
        report = cleanup.reconcile_orphans(self.ws, self.store.load)               # young: kept
        self.assertEqual((report["removed"], report["kept"]), ([], ["job-000001"]))
        self.assertTrue(self.ws.file_path("job-000001", "out.png").exists())

    def test_a_directory_that_cannot_be_removed_is_reported_and_marked_failed(self):
        self.job()
        self.store.rows["job-000001"].drive_verified = True
        marks = []
        original = self.ws.release
        self.ws.release = lambda j: (_ for _ in ()).throw(OSError("locked"))
        try:
            report = cleanup.reconcile_orphans(self.ws, self.store.load, lambda j, why: marks.append((j, why)))
        finally:
            self.ws.release = original
        self.assertEqual(len(report["errors"]), 1)
        self.assertEqual(marks, [("job-000001", "Failed")])                        # visible as a cleanup failure
        self.assertNotIn("locked", report["errors"][0])


if __name__ == "__main__":
    unittest.main()
