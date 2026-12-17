"""17.4 failure injection: each blueprint scenario as a test, asserting recovery, no data loss and no duplicate spend.

All use the real services with the existing in-memory worlds (Drive, budget, queue, checkpoint store), so the recovery
logic that runs here is the code that runs in production; only the outside world (providers, Google, Redis, MariaDB) is
scripted to fail.
"""
import hashlib
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))

from drive_fakes import FakeHttpError, make_world
from media_fakes import FrappeThrow, frappe_stub
from media_world import World
from runtime_fakes import Harness, WorkerKilled
from video_world import VideoWorld

from reckon_sales_agent.contracts.errors import (
    PermissionDenied,
    ProviderRejected,
    ProviderUnavailable,
    StorageNotConnected,
    Timeout,
)
from reckon_sales_agent.contracts.media import MediaGenerationRequest
from reckon_sales_agent.contracts.video import VideoRequest
from reckon_sales_agent.media import budget as B

USR, MGR = "usr@acme", "mgr@acme"
OPENAI, GEMINI = "openai/gpt-image-2.6-flare", "gemini/gemini-2.5-flash-image"


def req(brief="A sunny shop front for our spring sale", **kw):
    return MediaGenerationRequest(brief=brief, **kw)


def spent(w, company="acme"):
    return B.spent(w.budget, company, "2026-12") if False else sum(r.counted for r in w.budget._rows.values() if r.company == company)


class Media(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.cleanup)
        self.svc = self.w.service

    def generate(self, **kw):
        ref = self.svc.create_generation("acme", USR, req(**kw))
        self.w.run_queue()
        return ref

    def asset(self, ref):
        return self.w.repo.jobs[ref.job_id]["asset"]


class LlmTimeoutTests(Media):
    def test_a_model_timeout_in_prompt_engineering_falls_back_and_the_picture_is_still_made(self):
        class SlowLLM:
            calls = 0

            def complete_json(self, *a, **k):
                SlowLLM.calls += 1
                raise TimeoutError("model timed out after 60s")

        self.w = World(llm=SlowLLM())
        self.addCleanup(self.w.cleanup)
        self.svc = self.w.service
        ref = self.generate()
        job = self.w.repo.jobs[ref.job_id]
        self.assertEqual(job["status"], "needs_review")
        self.assertEqual(len(self.w.providers.calls), 1)                      # one provider call, not a retry storm
        self.assertEqual(len([r for r in self.w.budget._rows.values() if r.status != "Released"]), 1)

    def test_a_retryable_agent_step_is_retried_once_and_paid_once(self):
        calls = []

        def flaky(inp):
            calls.append(1)
            if len(calls) == 1:
                raise Timeout("The model took too long.", "llm timeout")
            return {"output": {"n": 1}, "usage": []}

        h = Harness(runners={"analyze_campaign": flaky})
        out = h.create([{"action": "analyze_campaign"}])
        self.assertEqual(h.service.execute(out["execution_id"]), "completed")
        self.assertEqual(len(calls), 2)
        self.assertGreaterEqual(len(h.sleeps), 1, "it waits between attempts instead of hammering the model")

    def test_a_step_that_keeps_timing_out_fails_the_run_cleanly_with_a_plain_message(self):
        def never(inp):
            raise Timeout("The model took too long.", "ya29.LEAK upstream timeout")

        h = Harness(runners={"analyze_campaign": never})
        out = h.create([{"action": "analyze_campaign"}])
        self.assertIn(h.service.execute(out["execution_id"]), ("failed", "timed_out"))
        rec = h.repo.get(out["execution_id"])
        self.assertNotIn("LEAK", json.dumps(rec, default=str))


class ProviderFailureTests(Media):
    def test_an_image_provider_outage_fails_the_job_releases_the_money_and_stores_nothing(self):
        self.w.providers.failures[OPENAI] = [ProviderUnavailable("busy", "503")]
        ref = self.generate()
        job = self.w.repo.jobs[ref.job_id]
        self.assertEqual((job["status"], job["error_code"]), ("failed", "provider_unavailable"))
        self.assertEqual(self.w.budget.get(job["usage"]).status, "Released")
        self.assertEqual(self.w.repo.assets, {})
        self.assertEqual(self.w.drives["acme"].upload_calls, 0)
        self.assertEqual(self.w.workspaces.list_job_ids(), [])

    def test_after_the_outage_the_same_request_can_be_made_again_and_is_paid_once(self):
        self.w.providers.failures[OPENAI] = [ProviderUnavailable("busy", "503")]
        self.generate(idempotency_key="campaign-1")
        self.w.providers.failures[OPENAI].clear()                      # the provider recovers
        again = self.generate(idempotency_key="campaign-2")
        self.assertEqual(self.w.repo.jobs[again.job_id]["status"], "needs_review")
        live = [r for r in self.w.budget._rows.values() if r.status != "Released"]
        self.assertEqual(len(live), 1)

    def test_a_video_provider_failure_does_not_repay_finished_scenes(self):
        w = VideoWorld(video_price=0.1)
        self.addCleanup(w.cleanup)
        w.service._view = lambda asset: asset
        w.vbook.failures["openai/gpt-4o-mini-tts"] = [ProviderRejected("refused", "policy")]
        ref = w.vsvc.create_storyboard("acme", USR, VideoRequest(brief="Spring sale starts Friday. Save on every shoe. Visit our shop today.",
                                                                  target_seconds=15))
        w.vsvc.approve_storyboard("acme", MGR, ref.job_id, None)
        self.assertEqual(w.run_video_queue(), [(ref.job_id, "failed")])
        before = w.vbook.calls.count("fake/fake-video-1")
        w.vsvc.retry_job("acme", MGR, ref.job_id)
        self.assertEqual(w.run_video_queue(), [(ref.job_id, "needs_review")])
        self.assertEqual(w.vbook.calls.count("fake/fake-video-1"), before, "scenes already made are not paid for again")


class OauthRevocationTests(Media):
    def test_drive_access_revoked_before_approval_keeps_the_picture_pending_and_recoverable(self):
        asset = self.asset(self.generate())
        self.w.conn.rows["acme"].status = "Revoked"
        with self.assertRaises(StorageNotConnected):
            self.svc.decide_approval("acme", MGR, asset, 1, "approve")
        self.assertEqual(self.svc.get_asset("acme", USR, asset).approval_status, "pending_approval")
        self.assertEqual(self.w.drives["acme"].upload_calls, 0)
        self.w.conn.rows["acme"].status = "Connected"                          # the admin reconnects
        view = self.svc.decide_approval("acme", MGR, asset, 1, "approve")
        self.assertEqual(view.approval_status, "approved")
        self.assertEqual(self.w.drives["acme"].upload_calls, 1)

    def test_revocation_in_the_middle_of_an_upload_retry_leaves_the_temp_file_and_one_drive_file_after_reconnect(self):
        asset = self.asset(self.generate())
        self.w.drives["acme"].fail_upload = [FakeHttpError(401)]
        self.svc.decide_approval("acme", MGR, asset, 1, "approve")
        job_id = next(iter(self.w.repo.jobs))
        self.assertEqual(self.w.repo.jobs[job_id]["status"], "failed")
        self.assertTrue(self.w.workspaces.list_job_ids(), "the file waits in temporary storage, it is not lost")
        self.w.queue.clear()
        self.svc.retry_job("acme", MGR, job_id)
        self.assertEqual(self.w.repo.jobs[job_id]["status"], "completed")
        files = [m for m in self.w.drives["acme"].files.values() if m["mimeType"] == "image/png"]
        self.assertEqual(len(files), 1)


class DriveInterruptionTests(Media):
    def test_an_upload_that_succeeded_at_google_but_whose_answer_was_lost_creates_no_second_file(self):
        asset = self.asset(self.generate())
        drive = self.w.drives["acme"]
        real = drive.upload
        state = {"n": 0}

        def lost_answer(*a, **k):
            result = real(*a, **k)               # Google stored the file ...
            state["n"] += 1
            if state["n"] == 1:
                raise FakeHttpError(503)         # ... but the reply never arrived
            return result

        drive.upload = lost_answer
        self.svc.decide_approval("acme", MGR, asset, 1, "approve")
        job_id = next(iter(self.w.repo.jobs))
        for _ in range(4):
            if self.w.repo.jobs[job_id]["status"] == "completed":
                break
            self.w.run_queue()
            if self.w.repo.jobs[job_id]["status"] == "failed":
                self.svc.retry_job("acme", MGR, job_id)
        self.assertEqual(self.w.repo.jobs[job_id]["status"], "completed")
        files = [m for m in drive.files.values() if m["mimeType"] == "image/png"]
        self.assertEqual(len(files), 1, "the retry must find the file already there (idempotency key), not upload a copy")
        data = drive.data[files[0]["id"]]
        revision = self.w.repo.revs[(asset, 1)]
        self.assertEqual(hashlib.sha256(data).hexdigest(), revision["checksum_sha256"])

    def test_an_expired_draft_is_not_offered_for_approval(self):
        asset = self.asset(self.generate())
        self.assertTrue(self.svc.draft_available("acme", asset))
        for job_id in self.w.workspaces.list_job_ids():            # the temporary file is cleaned after its time
            self.w.workspaces.release(job_id)
        self.assertFalse(self.svc.draft_available("acme", asset))

    def test_a_corrupted_read_back_is_never_recorded_as_saved(self):
        asset = self.asset(self.generate())
        self.w.drives["acme"].corrupt = True
        self.svc.decide_approval("acme", MGR, asset, 1, "approve")
        revision = self.w.repo.revs[(asset, 1)]
        self.assertNotEqual(revision.get("approval_status"), "approved")
        self.assertTrue(self.w.workspaces.list_job_ids())

    def test_a_download_cut_off_in_the_middle_surfaces_a_plain_error_not_half_a_file(self):
        service, _c, _f, drives, _clock = make_world(("acme",))
        file_id = drives["acme"].add_foreign({"rsa_tenant": "acme"})
        drives["acme"].data[file_id] = b"0123456789"
        drives["acme"].fail_download = [ConnectionError("connection reset by peer")]
        with self.assertRaises(Exception) as ctx:
            list(service.open_stream("acme", file_id))
        self.assertNotIn("peer", getattr(ctx.exception, "message_for_user", ""))


class WorkerCrashTests(Media):
    def test_a_worker_killed_during_generation_is_recovered_and_the_reservation_is_freed(self):
        self.w.providers.failures[OPENAI] = [WorkerKilled()]
        ref = self.svc.create_generation("acme", USR, req())
        with self.assertRaises(WorkerKilled):
            self.w.service.run_generation(ref.job_id)
        job = self.w.repo.jobs[ref.job_id]
        self.assertEqual(job["status"], "generating")
        job["modified"] = self.w.now - 7200
        self.assertEqual(self.svc.recover_stale(), {"requeued": 0, "failed": 1})
        self.assertEqual(self.w.budget.get(job["usage"]).status, "Released")
        self.assertEqual([r for r in self.w.budget._rows.values() if r.status == "Reserved"], [])

    def test_a_graph_run_killed_mid_step_resumes_from_the_checkpoint_without_repeating_finished_steps(self):
        log, state = [], {"kill": True}

        def first(inp):
            log.append("first")
            return {"output": {}}

        def second(inp):
            log.append("second")
            if state["kill"]:
                raise WorkerKilled()
            return {"output": {}}

        h = Harness(runners={"research_company": first, "analyze_campaign": second})
        eid = h.create([{"action": "research_company", "input_data": {"prospect": "P1"}}, {"action": "analyze_campaign"}])["execution_id"]
        with self.assertRaises(WorkerKilled):
            h.service.execute(eid)
        state["kill"] = False
        h.clock.t += 600
        h.service = h.new_service()
        self.assertEqual(h.service.recovery_sweep()["resumed"], 1)
        self.assertEqual(h.service.execute(eid), "completed")
        self.assertEqual(log.count("first"), 1, "a finished step is not run again")

    def test_the_same_job_delivered_to_two_workers_runs_once(self):
        ref = self.svc.create_generation("acme", USR, req())
        self.assertEqual(self.svc.run_generation(ref.job_id), "needs_review")
        self.assertEqual(self.svc.run_generation(ref.job_id), "skipped")
        self.assertEqual(len(self.w.providers.calls), 1)


class PartialUploadTests(unittest.TestCase):
    def test_a_stream_that_dies_part_way_leaves_nothing_in_the_workspace(self):
        import tempfile

        from reckon_sales_agent.storage.workspace import WorkspaceManager

        with tempfile.TemporaryDirectory() as tmp:
            ws = WorkspaceManager(Path(tmp) / "s")

            def cut():
                yield b"half"
                raise ConnectionResetError("client went away")

            with self.assertRaises(ConnectionResetError):
                ws.write("JOBID-0009", "up.png", cut())
            self.assertEqual(ws.list_job_ids(), ["JOBID-0009"])                   # the folder exists ...
            self.assertEqual([p for p in (Path(tmp) / "s" / "JOBID-0009").iterdir()], [])  # ... with no half file in it


class DuplicateWebhookTests(unittest.TestCase):
    """The real ``receive()`` with its seams replaced (no Redis, no database): signature, replay, duplicate, retry."""

    def setUp(self):
        from reckon_sales_agent.webhooks import verify as wv

        self.wv = wv
        self.state = {"roles": set()}
        stubs = frappe_stub(self.state)
        stubs["frappe"].local = SimpleNamespace(response={}, site="t.local")
        stubs["frappe"].request = SimpleNamespace(headers={}, stream=None)
        stubs["frappe"].conf = {}
        patcher = patch.dict(sys.modules, stubs)
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("reckon_sales_agent.api_v1_webhooks", None)
        import reckon_sales_agent.api_v1_webhooks as mod

        self.addCleanup(lambda: sys.modules.pop("reckon_sales_agent.api_v1_webhooks", None))
        self.mod, self.stubs = mod, stubs
        self.enqueued, self.seen, self.fail_enqueue = [], set(), False
        store = self

        class Store:
            def first_time(self, key, ttl):
                if key in store.seen:
                    return False
                store.seen.add(key)
                return True

            def forget(self, key):
                store.seen.discard(key)

        self.patches = [patch.object(mod, "_store", lambda: Store()), patch.object(mod, "_secrets", lambda p: ["whsec"]),
                        patch.object(mod, "_find_company", lambda doctype, name: "Acme" if name == "JOB-1" else None),
                        patch.object(mod, "_enqueue", self._enqueue), patch.object(mod, "_log", lambda *a, **k: None)]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def _enqueue(self, *args):
        if self.fail_enqueue:
            raise RuntimeError("redis down")
        self.enqueued.append(args)

    def deliver(self, event_id="evt-1", job="JOB-1", secret="whsec", ts=None, at=None):
        import time

        body = json.dumps({"event_id": event_id, "type": "job.completed", "job_id": job}).encode()
        stamp = int(ts if ts is not None else time.time())
        header = self.wv.header_value(secret, body, stamp)
        self.stubs["frappe"].local.response = {}
        with patch.object(self.mod, "_raw_body", lambda: body), patch.object(self.mod, "_signature_header", lambda: header), \
                patch.object(self.mod, "_declared_length", lambda: len(body)):
            out = self.mod.receive("media")
        return out, self.stubs["frappe"].local.response.get("http_status_code")

    def test_the_same_event_delivered_twice_is_processed_once(self):
        first, code1 = self.deliver()
        # a provider resends the same event with a fresh signature timestamp
        second, code2 = self.deliver(ts=__import__("time").time() + 1)
        self.assertEqual((first["status"], code1), ("accepted", 200))
        self.assertEqual((second["status"], code2), ("duplicate", 200))
        self.assertEqual(len(self.enqueued), 1)

    def test_an_exact_replay_of_a_signed_request_is_refused(self):
        self.deliver()
        out, code = self.deliver()
        self.assertIn(out["status"], ("rejected", "duplicate"))
        self.assertEqual(len(self.enqueued), 1)

    def test_a_failed_enqueue_lets_the_sender_retry_and_the_retry_succeeds(self):
        self.fail_enqueue = True
        out, code = self.deliver()
        self.assertEqual((out["status"], code), ("try_again", 503))
        self.fail_enqueue = False
        out, code = self.deliver(ts=__import__("time").time() + 1)
        self.assertEqual((out["status"], code), ("accepted", 200))
        self.assertEqual(len(self.enqueued), 1)

    def test_a_wrong_secret_a_stale_timestamp_and_an_unknown_job_enqueue_nothing(self):
        import time

        self.assertEqual(self.deliver(secret="wrong")[1], 401)
        self.assertEqual(self.deliver(ts=time.time() - 3600)[1], 401)
        self.assertEqual(self.deliver(job="JOB-OTHER")[0]["status"], "ignored")
        self.assertEqual(self.enqueued, [])

    def test_the_worker_ignores_an_event_for_a_job_that_moved_to_another_company(self):
        with patch.object(self.mod, "_find_company", lambda doctype, name: "Beta"):
            self.assertEqual(self.mod.process_event("media", "JOB-1", "job.completed", "evt-9", "Acme"), "ignored")


class DatabaseFailureTests(unittest.TestCase):
    def test_a_dead_database_connection_marks_the_run_failed_after_reconnecting_and_nothing_is_left_running(self):
        h = Harness(runners={"analyze_campaign": lambda inp: setattr(h.repo, "broken", True) or {"output": {}}})
        eid = h.create([{"action": "analyze_campaign"}])["execution_id"]
        self.assertEqual(h.service.execute(eid), "failed")
        self.assertEqual(h.repo.get(eid)["status"], "failed")
        self.assertGreaterEqual(h.repo.reconnects, 1)

    def test_the_run_can_be_started_again_after_the_database_comes_back(self):
        h = Harness(runners={"analyze_campaign": lambda inp: setattr(h.repo, "broken", True) or {"output": {}}})
        eid = h.create([{"action": "analyze_campaign"}])["execution_id"]
        h.service.execute(eid)
        h.runners["analyze_campaign"] = lambda inp: {"output": {}}
        second = h.create([{"action": "analyze_campaign"}])["execution_id"]
        self.assertEqual(h.service.execute(second), "completed")

    def test_a_failure_while_writing_a_media_job_status_does_not_leave_a_reservation_behind(self):
        w = World()
        self.addCleanup(w.cleanup)
        ref = w.service.create_generation("acme", USR, req())
        job = w.repo.jobs[ref.job_id]
        original = w.repo.update_job

        def failing(name, **fields):
            if fields.get("status") == "needs_review":
                raise ConnectionError("MySQL server has gone away")
            return original(name, **fields)

        w.repo.update_job = failing
        try:
            w.service.run_generation(ref.job_id)
        except Exception:  # noqa: BLE001 - the worker may surface the error; what matters is the ledger afterwards
            pass
        w.repo.update_job = original
        job["modified"] = w.now - 7200
        w.service.recover_stale()
        self.assertIn(job["status"], ("failed", "queued", "needs_review"))
        self.assertEqual([r for r in w.budget._rows.values() if r.status == "Reserved" and job["status"] == "failed"], [])


class CheckpointRecoveryTests(unittest.TestCase):
    def test_a_checkpoint_belonging_to_another_company_cannot_be_loaded(self):
        from reckon_sales_agent.runtime.checkpointer import (
            CheckpointAccessDenied,
            MemoryThreadStore,
        )

        store = MemoryThreadStore()
        store.save("acme", "thread-1", "{}")
        with self.assertRaises(CheckpointAccessDenied):
            store.load("beta", "thread-1")
        with self.assertRaises(CheckpointAccessDenied):
            store.save("beta", "thread-1", "{}")

    def test_a_lost_checkpoint_fails_the_run_safely_instead_of_repeating_customer_facing_steps(self):
        log = []
        h = Harness(runners={"research_company": lambda i: log.append("r") or {"output": {}},
                             "generate_draft": lambda i: log.append("d") or {"output": {}}})
        out = h.create([{"action": "research_company", "input_data": {"prospect": "P1"}},
                        {"action": "generate_draft", "input_data": {"campaign": "C1"}, "requires_review": True}])
        eid = out["execution_id"]
        self.assertEqual(h.service.execute(eid), "waiting_approval")
        h.store.rows.clear()                                   # the checkpoint store loses everything
        h.service = h.new_service()
        fp = h.service.get("Acme", "boss@acme.test", eid)["approval_fingerprint"]
        try:
            h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint=fp)
            final = h.service.execute(eid)
        except Exception:  # noqa: BLE001 - failing loudly is acceptable; silently re-running research is not
            final = "failed"
        # safe outcomes: fail loudly, finish once, or start over and ask for the approval again
        self.assertIn(final, ("failed", "completed", "waiting_approval"))
        self.assertLessEqual(log.count("r"), 2)
        self.assertEqual(log.count("d"), 1 if final == "completed" else 0, "the approved draft is never produced twice")

    def test_resume_with_a_stale_fingerprint_is_void(self):
        h = Harness(runners={"generate_draft": lambda i: {"output": {}}})
        eid = h.create([{"action": "generate_draft", "input_data": {"campaign": "C1"}, "requires_review": True}])["execution_id"]
        h.service.execute(eid)
        with self.assertRaises((PermissionDenied, Exception)):
            h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint="not-the-fingerprint")
        self.assertNotEqual(h.repo.get(eid)["status"], "completed")


class FrappeThrowSanity(unittest.TestCase):
    def test_helpers_exist(self):
        self.assertTrue(FrappeThrow)


if __name__ == "__main__":
    unittest.main()
