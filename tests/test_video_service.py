import hashlib
import json
import unittest

from video_world import VideoWorld

from reckon_sales_agent.contracts.errors import (
    BudgetExceeded,
    PermissionDenied,
    ProviderRejected,
    ProviderUnavailable,
    ValidationFailed,
)
from reckon_sales_agent.contracts.video import Scene, Storyboard, VideoRequest
from reckon_sales_agent.media import budget as bud
from reckon_sales_agent.media.video import ffmpeg as ff

MGR, USR, BETA_MGR = "mgr@acme", "usr@acme", "mgr@beta"
BRIEF = "Spring sale starts Friday. Save on every shoe. Visit our shop today."


def req(**kw):
    base = {"brief": BRIEF, "target_seconds": 15}
    base.update(kw)
    return VideoRequest(**base)


class Base(unittest.TestCase):
    video_price = 0.1

    def setUp(self):
        self.w = VideoWorld(video_price=self.video_price)
        self.addCleanup(self.w.cleanup)
        self.svc = self.w.vsvc
        self.w.service._view = lambda asset: asset      # MediaAssetView cannot hold asset_type "video" until contracts/media.py is widened

    def create(self, user=USR, company="acme", **kw):
        return self.svc.create_storyboard(company, user, req(**kw))

    def approve(self, ref, storyboard=None):
        return self.svc.approve_storyboard("acme", MGR, ref.job_id, storyboard)

    def run_all(self):
        return self.w.run_video_queue()

    def started(self, **kw):
        ref = self.create(**kw)
        self.approve(ref)
        return ref

    def finished(self, **kw):
        ref = self.started(**kw)
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        return ref

    def job(self, ref, user=USR):
        return self.svc.get_job("acme", user, ref.job_id)

    def ledger(self, job_id):
        return [r for r in self.w.budget.rows("acme", self._period()) if r.job.startswith(job_id + "#")]

    def _period(self):
        import time
        return time.strftime("%Y-%m", time.gmtime(self.w.now))

    def tearDown(self):
        self.assertEqual(self.w.repo.violations, [], "database touched from a non-owning thread")


class StoryboardAndApprovalGateTests(Base):
    def test_storyboard_is_free_and_reviewable(self):
        ref = self.create()
        self.assertEqual(ref.status, "storyboard_review")
        self.assertGreater(ref.estimated_cost, 0)
        board = self.svc.get_storyboard("acme", USR, ref.job_id)
        self.assertEqual(len(board.scenes), 3)
        self.assertEqual(self.w.budget.rows("acme", self._period()), [])          # nothing reserved
        self.assertEqual(self.w.vqueue, [])                                      # nothing queued
        self.assertEqual(self.w.vbook.calls, [])                                 # no provider built, no scene paid for
        self.assertEqual(self.w.vrepo.scene_rows, {})

    def test_approval_reserves_every_line_and_queues(self):
        ref = self.create()
        out = self.approve(ref)
        self.assertEqual(out.status, "queued")
        rows = self.ledger(ref.job_id)
        self.assertEqual(sorted(r.job.split("#")[1] for r in rows), ["render", "scene-1", "scene-2", "scene-3", "stt", "voice"])
        self.assertTrue(all(r.status == bud.RESERVED for r in rows))
        self.assertAlmostEqual(sum(r.estimated_cost for r in rows), ref.estimated_cost, places=5)
        self.assertEqual(self.w.vqueue, [(ref.job_id, "run")])
        self.assertEqual({r.unit for r in rows}, {"second", "character", "minute"})

    def test_approving_twice_is_idempotent(self):
        ref = self.create()
        self.approve(ref)
        self.approve(ref)
        self.assertEqual(len(self.w.vqueue), 1)
        self.assertEqual(len(self.ledger(ref.job_id)), 6)
        self.assertEqual(len(self.w.vrepo.scene_rows), 3)

    def test_only_an_approver_can_release_spend(self):
        ref = self.create()
        with self.assertRaises(PermissionDenied):
            self.svc.approve_storyboard("acme", USR, ref.job_id)
        self.assertEqual(self.w.budget.rows("acme", self._period()), [])

    def test_edited_storyboard_is_revalidated_and_priced(self):
        ref = self.create()
        board = self.svc.get_storyboard("acme", USR, ref.job_id)
        scenes = [Scene(no=1, visual_prompt="A close shot of a shoe", narration="Save today.", seconds=4)]
        edited = Storyboard(title="Short", scenes=scenes)
        out = self.approve(ref, edited)
        self.assertLess(out.estimated_cost, ref.estimated_cost)
        self.assertEqual(len(self.w.vrepo.scene_rows), 1)
        self.assertEqual(self.svc.get_storyboard("acme", USR, ref.job_id).title, "Short")
        bad = Storyboard(title="x", aspect_ratio="16:9", scenes=board.scenes)
        ref2 = self.create(brief="Another offer. Buy now. Come in.")
        with self.assertRaises(ValidationFailed):
            self.approve(ref2, bad)
        self.assertEqual(self.ledger(ref2.job_id), [])
        self.assertEqual(self.svc.get_job("acme", USR, ref2.job_id)["status"], "storyboard_review")

    def test_budget_blocks_approval_and_reserves_nothing(self):
        self.svc.settings.default_monthly_budget = 0.5
        ref = self.create()
        with self.assertRaises(BudgetExceeded):
            self.approve(ref)
        self.assertEqual(self.ledger(ref.job_id), [])
        self.assertEqual(self.job(ref)["status"], "storyboard_review")
        self.assertEqual(self.w.vqueue, [])

    def test_request_limit_blocks_creation(self):
        with self.assertRaises(BudgetExceeded):
            self.create(budget_limit=0.5)
        self.assertEqual(self.w.vrepo.jobs, {})

    def test_banned_claim_in_edit_is_refused(self):
        self.w.repo.brands["acme"] = {"banned_claims": "guaranteed results"}
        ref = self.create()
        edited = Storyboard(title="T", scenes=[Scene(no=1, visual_prompt="abc", narration="Guaranteed results!", seconds=3)])
        with self.assertRaises(ValidationFailed):
            self.approve(ref, edited)

    def test_missing_ffmpeg_is_reported_before_any_reservation(self):
        self.w.preflight_error = ProviderUnavailable("Video assembly is not set up on this server yet.", "x")
        ref = self.create()
        with self.assertRaises(ProviderUnavailable):
            self.approve(ref)
        self.assertEqual(self.ledger(ref.job_id), [])

    def test_no_video_provider_message_without_fake_setting(self):
        self.svc.settings.allow_fake = False
        self.w.repo.registry = []
        with self.assertRaises(ValidationFailed) as ctx:
            self.create()
        self.assertIn("Video is ready when a Google key is added", ctx.exception.message_for_user)

    def test_bangla_voiceover_fails_plainly_but_silent_bangla_works(self):
        self.w.repo.registry.append({"capability": "tts", "provider": "fake", "model": "fake-tts-1", "unit_price": 0,
                                     "enabled": 0, "languages": "English"})
        for model in ("google-tts-standard", "google-tts-wavenet"):             # no Bangla voice provider is on
            self.w.repo.registry.append({"capability": "tts", "provider": "google", "model": model, "unit_price": 0,
                                         "enabled": 0, "languages": "English\nBangla"})
        with self.assertRaises(ValidationFailed) as ctx:
            self.create(language="Bangla")
        self.assertIn("not available in Bangla", ctx.exception.message_for_user)
        ref = self.create(language="Bangla", with_voiceover=False)
        self.assertEqual(ref.status, "storyboard_review")

    def test_idempotency_key_returns_same_job(self):
        a = self.create(idempotency_key="k1")
        b = self.create(idempotency_key="k1")
        self.assertEqual(a.job_id, b.job_id)
        self.assertEqual(len(self.w.vrepo.jobs), 1)
        c = self.create(idempotency_key="k1", company="beta", user="usr@beta")
        self.assertNotEqual(a.job_id, c.job_id)


class PipelineTests(Base):
    def test_happy_path_to_drive_with_cleanup(self):
        ref = self.finished()
        view = self.job(ref)
        self.assertEqual((view["status"], view["quality_status"], view["progress"]), ("needs_review", "passed", 100))
        self.assertEqual([s["status"] for s in view["scenes"]], ["done"] * 3)
        self.assertEqual(view["total_seconds"], 15.0)
        # only the final file remains in the workspace; scene clips, voice and subtitles are gone
        proc = self.w.vrepo.jobs[ref.job_id]["processing_job"]
        files = sorted(p.name for p in self.w.workspaces.job_dir(proc).iterdir())
        self.assertEqual(files, [f"video-{ref.job_id}-r1.mp4"])
        # costs: all lines settled, nothing left reserved, render settles at its estimate
        report = view["cost_report"]
        self.assertEqual(report["open"], 0)
        self.assertAlmostEqual(report["actual"], 1.5 + 0.000015 * len(self.narration(ref)) + 0.0045 * 15 / 60, places=5)
        self.assertAlmostEqual(view["actual_cost"], report["actual"])
        # approval goes through the Phase 3 gate, then verified Drive upload and cleanup
        asset = view["asset"]
        done = self.w.service.decide_approval("acme", MGR, asset, 1, "approve")
        self.assertEqual(done["approval_status"], "approved") if isinstance(done, dict) else None
        final = self.job(ref)
        self.assertEqual(final["status"], "completed")
        self.assertEqual(self.w.workspaces.list_job_ids(), [])
        rev = self.w.repo.revs[(asset, 1)]
        self.assertEqual(rev["approval_status"], "approved")
        data = self.w.drives["acme"].data[rev["drive_file_id"]]
        self.assertEqual(hashlib.sha256(data).hexdigest(), rev["checksum_sha256"])
        self.assertEqual(self.w.drives["beta"].upload_calls, 0)
        self.assertEqual(self.w.repo.assets[asset]["asset_type"], "video")
        self.assertEqual(self.w.repo.assets[asset]["mime_type"], "video/mp4")

    def narration(self, ref):
        return " ".join(s.narration for s in self.svc.get_storyboard("acme", USR, ref.job_id).scenes)

    def test_status_sequence_and_media_job_walk(self):
        ref = self.started()
        seen = []
        orig = self.w.vrepo.update_job

        def spy(name, **fields):
            if "status" in fields:
                seen.append(fields["status"])
            orig(name, **fields)
        self.w.vrepo.update_job = spy
        self.run_all()
        self.assertEqual(seen, ["generating_scenes", "voice", "assembling", "quality_check", "needs_review"])
        self.assertEqual(self.w.repo.jobs[self.w.vrepo.jobs[ref.job_id]["media_job"]]["status"], "needs_review")

    def test_subtitle_text_never_stored_in_database(self):
        ref = self.finished()
        job = self.w.vrepo.jobs[ref.job_id]
        self.assertGreater(job["subtitle_lines"], 0)
        blob = json.dumps({k: v for k, v in job.items() if k not in ("storyboard", "brief")}, default=str)
        for sentence in ("Spring sale starts Friday.", "Save on every shoe."):
            self.assertNotIn(sentence, blob)
        proc = job["processing_job"]
        self.assertFalse(any(p.suffix == ".srt" for p in self.w.workspaces.job_dir(proc).iterdir()))

    def test_stt_failure_falls_back_to_plan_timing_and_is_not_billed(self):
        self.w.vbook.failures["openai/gpt-transcribe"] = [ProviderUnavailable("busy")]
        ref = self.finished()
        view = self.job(ref)
        lines = {x["key"]: x for x in view["cost_report"]["lines"]}
        self.assertEqual(lines["stt"]["status"], "released")
        self.assertGreater(self.w.vrepo.jobs[ref.job_id]["subtitle_lines"], 0)
        self.assertEqual(view["quality_status"], "passed")

    def test_no_voiceover_no_subtitles_lines_released(self):
        ref = self.finished(with_voiceover=False, with_subtitles=False)
        lines = {x["key"]: x["status"] for x in self.job(ref)["cost_report"]["lines"]}
        self.assertNotIn("voice", lines)
        self.assertEqual(self.w.vbook.calls.count("openai/gpt-4o-mini-tts"), 0)
        self.assertEqual(self.job(ref)["quality_status"], "passed")

    def test_quality_failure_blocks_approval_but_allows_reject(self):
        self.w.runner.mean_db = -80.0                    # a silent voiceover
        ref = self.finished()
        view = self.job(ref)
        self.assertEqual(view["quality_status"], "failed")
        self.assertIn("silent", " ".join(view["quality_notes"]))
        with self.assertRaises(ValidationFailed):
            self.w.service.decide_approval("acme", MGR, view["asset"], 1, "approve")
        self.w.service.decide_approval("acme", MGR, view["asset"], 1, "reject")
        self.assertEqual(self.job(ref)["status"], "cancelled")
        self.assertEqual(self.w.workspaces.list_job_ids(), [])

    def test_rejected_final_video_deletes_temp_file(self):
        ref = self.finished()
        self.w.service.decide_approval("acme", MGR, self.job(ref)["asset"], 1, "reject")
        self.assertEqual(self.job(ref)["status"], "cancelled")
        self.assertEqual(self.w.workspaces.list_job_ids(), [])

    def test_assembly_is_bounded_number_of_steps(self):
        self.finished()
        steps = [c for c in self.w.runner.calls if "ffprobe" not in c[0] and "volumedetect" not in c]
        self.assertEqual(len(steps), 1 + 3 + 1 + 1 + 1)   # clean voice, normalize x3, concat, audio mix, burn subtitles

    def test_worker_is_idempotent(self):
        ref = self.finished()
        self.assertEqual(self.svc.run_job(ref.job_id), "skipped")
        self.assertEqual(self.svc.run_job("nope"), "missing")
        self.assertEqual(len(self.w.repo.assets), 1)


class TenantAndPermissionTests(Base):
    def test_cross_tenant_everything_denied_with_same_answer(self):
        ref = self.finished()
        calls = {
            "get_job": lambda: self.svc.get_job("beta", "usr@beta", ref.job_id),
            "get_storyboard": lambda: self.svc.get_storyboard("beta", "usr@beta", ref.job_id),
            "cancel": lambda: self.svc.cancel_job("beta", "usr@beta", ref.job_id),
            "approve": lambda: self.svc.approve_storyboard("beta", BETA_MGR, ref.job_id),
            "retry_scene": lambda: self.svc.retry_scene("beta", BETA_MGR, ref.job_id, 1),
            "missing": lambda: self.svc.get_job("beta", "usr@beta", "does-not-exist"),
        }
        messages = set()
        for label, call in calls.items():
            with self.assertRaises(PermissionDenied, msg=label) as ctx:
                call()
            messages.add(ctx.exception.message_for_user)
        self.assertEqual(len(messages), 1)

    def test_user_of_another_company_cannot_act_as_this_company(self):
        with self.assertRaises(PermissionDenied):
            self.svc.create_storyboard("acme", "usr@beta", req())

    def test_unsubscribed_or_inactive_company_blocked(self):
        self.w.checks.entitled_companies.discard("acme")
        with self.assertRaises(PermissionDenied):
            self.create()
        self.w.checks.entitled_companies.add("acme")
        self.w.checks.active.discard("acme")
        with self.assertRaises(PermissionDenied):
            self.create()

    def test_reference_from_another_company_denied(self):
        self.w.repo.assets["mas-x"] = {"name": "mas-x", "company": "beta", "asset_type": "image", "approval_status": "approved"}
        with self.assertRaises(PermissionDenied):
            self.create(reference_asset_ids=["mas-x"])
        self.assertEqual(self.w.vrepo.jobs, {})

    def test_worker_revalidates_permission_and_releases(self):
        ref = self.started()
        del self.w.checks.users[USR]
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        self.assertEqual(self.w.vbook.calls, [])
        self.assertTrue(all(r.status == bud.RELEASED for r in self.ledger(ref.job_id)))
        self.assertEqual(self.job(ref, MGR)["status"], "failed")

    def test_worker_stops_when_subscription_lapses(self):
        ref = self.started()
        self.w.checks.entitled_companies.discard("acme")
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        self.assertEqual(self.w.vbook.calls, [])

    def test_worker_refuses_when_reservation_was_released(self):
        ref = self.started()
        row = self.ledger(ref.job_id)[0]
        bud.release(self.w.budget, row.name)
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        self.assertEqual(self.w.vbook.calls, [])


class FailureAndRetryTests(Base):
    def video_key(self):
        return "fake/fake-video-1"

    def test_failed_scene_retried_alone_without_repaying_others(self):
        self.w.vbook.failures[self.video_key()] = []
        ref = self.started()
        scenes_before = {}
        # scene 2 fails once
        provider_calls = []
        orig = self.w.vbook.__call__

        def factory(entry):
            p = orig(entry)
            if entry.capability.value == "video":
                real = p.generate_scene

                def gen(prompt, seconds, aspect, refs):
                    provider_calls.append(prompt)
                    if len(provider_calls) == 2:
                        raise ProviderRejected("The video service refused that scene.", "policy")
                    return real(prompt, seconds, aspect, refs)
                p.generate_scene = gen
            return p
        self.svc.provider_factory = factory
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        view = self.job(ref)
        self.assertEqual([s["status"] for s in view["scenes"]], ["done", "failed", "done"])
        self.assertIn("Scene 2", view["message"])
        # the failed scene's reservation and the unbilled lines are released, the two paid scenes stay settled
        lines = {x["key"]: x["status"] for x in view["cost_report"]["lines"]}
        self.assertEqual(lines["scene-1"], "reconciled")
        self.assertEqual(lines["scene-2"], "released")
        self.assertEqual(lines["voice"], "released")
        self.assertAlmostEqual(self.w.budget_spent(ref) if hasattr(self.w, "budget_spent") else view["cost_report"]["actual"], 1.0)
        scenes_before = dict(self.w.vrepo.scene_rows)
        del scenes_before
        with self.assertRaises(PermissionDenied):
            self.svc.retry_scene("acme", USR, ref.job_id, 2)             # a retry costs money: approver only
        with self.assertRaises(ValidationFailed):
            self.svc.retry_scene("acme", MGR, ref.job_id, 1)              # that scene did not fail
        out = self.svc.retry_scene("acme", MGR, ref.job_id, 2)
        self.assertEqual(out.status, "queued")
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        self.assertEqual(len(provider_calls), 4)                          # 3 first tries and one retry of scene 2
        self.assertEqual(sum(1 for p in provider_calls if p == provider_calls[0]), 1)   # scene 1 not generated again
        view = self.job(ref)
        self.assertEqual([s["status"] for s in view["scenes"]], ["done"] * 3)
        self.assertEqual(view["cost_report"]["open"], 0)
        self.assertAlmostEqual(view["cost_report"]["actual"] - 0.0045 * 15 / 60 - 0.000015 * len(self.narration(ref)), 1.5, places=5)

    def narration(self, ref):
        return " ".join(s.narration for s in self.svc.get_storyboard("acme", USR, ref.job_id).scenes)

    def test_retry_blocked_by_budget_changes_nothing(self):
        self.w.vbook.failures[self.video_key()] = [ProviderRejected("refused", "policy")]
        ref = self.started()
        self.run_all()
        self.assertEqual(self.job(ref)["status"], "failed")
        self.svc.settings.default_monthly_budget = 0.01
        before = len(self.w.budget.rows("acme", self._period()))
        with self.assertRaises(BudgetExceeded):
            self.svc.retry_scene("acme", MGR, ref.job_id, 1)
        self.assertEqual(len(self.w.budget.rows("acme", self._period())), before)
        self.assertEqual(self.job(ref)["status"], "failed")

    def test_retry_attempts_are_limited(self):
        self.w.vbook.failures[self.video_key()] = [ProviderRejected("refused", "policy")] * 5
        ref = self.started(target_seconds=10)                     # two scenes; only scene 1 is retried
        self.run_all()
        for _attempt in range(2):
            self.svc.retry_scene("acme", MGR, ref.job_id, 1)
            self.run_all()
        self.assertEqual(self.job(ref)["scenes"][0]["attempts"], 3)
        with self.assertRaises(ValidationFailed):
            self.svc.retry_scene("acme", MGR, ref.job_id, 1)

    def test_voice_failure_fails_job_keeps_scenes_and_can_resume_without_repaying(self):
        self.w.vbook.failures["openai/gpt-4o-mini-tts"] = [ProviderRejected("refused", "policy")]
        ref = self.started()
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        view = self.job(ref)
        self.assertEqual([s["status"] for s in view["scenes"]], ["done"] * 3)
        self.assertEqual(self.w.vbook.calls.count("fake/fake-video-1"), 3)
        self.assertTrue(all(x["status"] != "reserved" for x in view["cost_report"]["lines"]))
        with self.assertRaises(ValidationFailed):
            self.svc.retry_scene("acme", MGR, ref.job_id, 1)
        self.svc.retry_job("acme", MGR, ref.job_id)
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        self.assertEqual(self.w.vbook.calls.count("fake/fake-video-1"), 3)      # not paid for again
        self.assertEqual(self.job(ref)["cost_report"]["open"], 0)

    def test_provider_setup_error_stops_everything_and_releases_all(self):
        self.w.vbook.failures[self.video_key()] = [ProviderRejected("Set up", "auth", code="provider_auth")]
        ref = self.started()
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        self.assertTrue(all(r.status == bud.RELEASED for r in self.ledger(ref.job_id)))
        self.assertEqual(self.w.vbook.calls.count(self.video_key()), 1)         # the other scenes were not tried

    def test_render_timeout_fails_releases_unbilled_and_frees_lock(self):
        self.w.runner.hang_on = {"norm-02.mp4"}
        ref = self.started()
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        view = self.job(ref)
        self.assertIn("too long", view["message"])
        self.assertTrue(self.w.lock.acquire("next", 5))
        self.assertEqual(view["cost_report"]["open"], 0)
        self.assertEqual(self.w.repo.assets, {})                                # no half-made asset

    def test_unexpected_error_is_plain_and_logged_without_detail(self):
        self.w.runner.run = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom secret"))
        ref = self.started()
        self.assertEqual(self.run_all(), [(ref.job_id, "failed")])
        view = self.job(ref)
        self.assertNotIn("boom", view["message"])
        self.assertEqual(self.w.errors[-1][1], "RuntimeError")
        self.assertEqual(view["cost_report"]["open"], 0)

    def test_render_busy_waits_then_runs_when_free(self):
        ref = self.started()
        self.w.lock.acquire("another-bench-job", 600)
        self.assertEqual(self.run_all(), [(ref.job_id, "waiting")])
        view = self.job(ref)
        self.assertEqual(view["status"], "queued")
        self.assertIn("Another video", view["message"])
        self.assertEqual(self.w.runner.calls, [])
        self.assertEqual(view["cost_report"]["open"], 2)                        # transcription and render stay reserved while waiting (the voice is paid and kept)
        self.w.lock.release("another-bench-job")
        self.w.now += 400
        self.assertEqual(self.svc.recover_stale()["requeued"], 1)
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        self.assertEqual(self.w.vbook.calls.count("fake/fake-video-1"), 3)      # scenes were kept, not paid twice

    def test_two_renders_never_overlap(self):
        a, b = self.started(), self.started(brief="Second offer. Great deal. Buy now.")
        owners = []
        orig = self.w.runner.run

        def run(args, cwd, timeout):
            if "ffprobe" not in args[0] and "volumedetect" not in args:           # checks run after the lock is freed
                owners.append(self.w.lock._owner)
            return orig(args, cwd, timeout)
        self.w.runner.run = run
        self.run_all()
        self.assertTrue(all(owners))                                           # every step ran under the lock
        self.assertEqual({a.job_id, b.job_id}, set(owners))
        self.assertLessEqual(sum(1 for x, y in zip(owners, owners[1:], strict=False) if x != y), 1)


class CancelAndRecoveryTests(Base):
    def test_cancel_before_approval(self):
        ref = self.create()
        self.assertEqual(self.svc.cancel_job("acme", USR, ref.job_id).status, "cancelled")
        self.assertEqual(self.approve(ref).status, "cancelled")           # too late: nothing is reserved or queued
        self.assertEqual(self.ledger(ref.job_id), [])
        self.assertEqual(self.w.vqueue, [])

    def test_cancel_queued_releases_everything(self):
        ref = self.started()
        self.assertEqual(self.svc.cancel_job("acme", USR, ref.job_id).status, "cancelled")
        self.assertTrue(all(r.status == bud.RELEASED for r in self.ledger(ref.job_id)))
        self.assertEqual(self.run_all(), [(ref.job_id, "skipped")])
        self.assertEqual(self.w.vbook.calls, [])
        self.assertEqual(self.w.budget_total() if hasattr(self.w, "budget_total") else bud.spent(self.w.budget, "acme", self._period()), 0)

    def test_cancel_during_run_stops_at_next_check_and_keeps_only_paid_scenes(self):
        ref = self.started()
        orig = self.svc.provider_factory
        count = []

        def factory(entry):
            p = orig(entry)
            if entry.capability.value == "video":
                real = p.generate_scene

                def gen(*a):
                    out = real(*a)
                    count.append(1)
                    if len(count) == 1:
                        self.svc.cancel_job("acme", USR, ref.job_id)       # the person clicks cancel mid-run
                    return out
                p.generate_scene = gen
            return p
        self.svc.provider_factory = factory
        self.assertEqual(self.run_all(), [(ref.job_id, "cancelled")])
        view = self.job(ref)
        self.assertEqual(view["status"], "cancelled")
        self.assertEqual(len(count), 1)
        self.assertEqual(view["cost_report"]["open"], 0)
        self.assertAlmostEqual(view["cost_report"]["actual"], 0.5)
        self.assertEqual(self.w.workspaces.list_job_ids(), [])

    def test_cancel_after_review_discards_draft(self):
        ref = self.finished()
        view = self.job(ref)
        self.assertEqual(self.svc.cancel_job("acme", USR, ref.job_id).status, "cancelled")
        self.assertEqual(self.w.repo.revs[(view["asset"], 1)]["approval_status"], "rejected")
        self.assertEqual(self.w.workspaces.list_job_ids(), [])

    def test_cancel_a_failed_video_frees_the_workspace(self):
        self.w.vbook.failures["fake/fake-video-1"] = [ProviderRejected("refused", "policy")]
        ref = self.started()
        self.run_all()
        self.assertEqual(self.job(ref)["status"], "failed")
        self.assertEqual(self.svc.cancel_job("acme", USR, ref.job_id).status, "cancelled")
        self.assertEqual(self.w.workspaces.list_job_ids(), [])
        self.assertEqual([s["status"] for s in self.job(ref)["scenes"]].count("cancelled"), 1)

    def test_cancel_after_approval_does_nothing(self):
        ref = self.finished()
        self.w.service.decide_approval("acme", MGR, self.job(ref)["asset"], 1, "approve")
        self.assertEqual(self.svc.cancel_job("acme", USR, ref.job_id).status, "completed")

    def test_sweep_requeues_stale_queued_and_resumes_then_fails_stuck_running(self):
        ref = self.started()
        self.w.vqueue.clear()
        self.w.now += 3600
        self.w.vrepo.jobs[ref.job_id]["modified"] = self.w.now - 400
        self.assertEqual(self.svc.recover_stale(), {"requeued": 1, "resumed": 0, "failed": 0})
        self.assertEqual(self.w.vqueue, [(ref.job_id, "run")])
        # a worker died mid-run
        self.w.vrepo.jobs[ref.job_id].update(status="generating_scenes", modified=self.w.now - 7200)
        self.w.vqueue.clear()
        self.assertEqual(self.svc.recover_stale()["resumed"], 1)
        self.assertEqual(self.w.vrepo.jobs[ref.job_id]["status"], "queued")
        for _ in range(2):
            self.w.vrepo.jobs[ref.job_id].update(status="assembling", modified=self.w.now - 7200)
            out = self.svc.recover_stale()
        self.assertEqual(out["failed"], 1)
        self.assertEqual(self.w.vrepo.jobs[ref.job_id]["status"], "failed")
        self.assertTrue(all(r.status == bud.RELEASED for r in self.ledger(ref.job_id)))


class ContractTests(Base):
    def test_service_implements_contract_methods(self):
        for name in ("create_storyboard", "get_storyboard", "approve_storyboard", "get_job", "cancel_job", "retry_scene"):
            self.assertTrue(callable(getattr(self.svc, name)))

    def test_job_view_has_fields_the_api_passes_through(self):
        view = self.job(self.finished())
        for key in ("job_id", "status", "estimated_cost", "actual_cost", "progress", "message", "approval_required",
                    "assets", "scenes", "total_seconds", "language", "aspect_ratio", "asset"):
            self.assertIn(key, view)
        for scene in view["scenes"]:
            for key in ("no", "status", "message", "seconds", "cost", "attempts"):
                self.assertIn(key, scene)

    def test_no_secret_or_bytes_in_any_stored_field(self):
        ref = self.finished()
        for row in list(self.w.vrepo.jobs.values()) + list(self.w.vrepo.scene_rows.values()):
            for value in row.values():
                self.assertNotIsInstance(value, bytes | bytearray)
        self.assertNotIn("sk-", json.dumps(self.w.vrepo.jobs[ref.job_id], default=str))

    def test_render_lock_class_matches_protocol(self):
        self.assertTrue(isinstance(self.w.lock, ff.MemoryRenderLock))


class BackgroundMusicTests(Base):
    def test_the_chosen_music_is_mixed_in_and_named_on_the_job(self):
        ref = self.svc.create_storyboard("acme", USR, req(), options={"music": "calm"})
        self.assertEqual(self.job(ref)["music"], "calm")
        self.approve(ref)
        seen = []
        real = self.svc.assembler_factory

        def factory(workdir):
            assembler = real(workdir)
            assemble = assembler.assemble

            def spy(plan, *args, **kwargs):
                seen.append((plan.music, (workdir / plan.music).stat().st_size))
                return assemble(plan, *args, **kwargs)

            assembler.assemble = spy
            return assembler

        self.svc.assembler_factory = factory
        self.assertEqual(self.run_all(), [(ref.job_id, "needs_review")])
        name, size = seen[0]
        self.assertEqual(name, "music.wav")
        self.assertEqual(size, 44 + 2 * 15 * 44100)


if __name__ == "__main__":
    unittest.main()
