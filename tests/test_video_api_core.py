"""Video Studio API: roles, Company from the server, validation, rate limits, approval, no leaks (no bench)."""
import json
import unittest

from video_fakes import ADMIN, MANAGER, NOBODY, USER, FakeVideoService, FrappeThrow, api  # noqa: I001

from reckon_sales_agent.contracts import ProviderUnavailable  # noqa: E402


def good(**kw):
    base = {"brief": "A 15 second ad for cooking oil"}
    base.update(kw)
    return base


class WhitelistTests(unittest.TestCase):
    def test_methods_and_rate_limits(self):
        with api() as (mod, *_):
            reads = ("get_storyboard", "get_job", "list_videos", "video_file")
            writes = ("create_storyboard", "approve_storyboard", "cancel_job", "retry_scene")
            for name in reads:
                self.assertEqual(getattr(mod, name)._whitelist["methods"], ["GET"], name)
            for name in writes:
                self.assertEqual(getattr(mod, name)._whitelist["methods"], ["POST"], name)
            for name in ("create_storyboard", "approve_storyboard", "retry_scene"):
                self.assertTrue(hasattr(getattr(mod, name), "_rate"), name)

    def test_no_endpoint_accepts_a_company(self):
        import inspect
        with api() as (mod, *_):
            for name in ("create_storyboard", "get_storyboard", "approve_storyboard", "get_job", "cancel_job",
                         "retry_scene", "list_videos", "video_file"):
                params = inspect.signature(getattr(mod, name)).parameters
                self.assertFalse({"company", "tenant", "user"} & set(params), name)


class CreateTests(unittest.TestCase):
    def test_a_user_can_create_and_the_company_comes_from_the_server(self):
        with api(roles=USER) as (mod, svc, _m, _s):
            ref = mod.create_storyboard(**good(language="Bangla", aspect_ratio="1:1", target_seconds="20",
                                               with_voiceover=0, with_subtitles="1", campaign="CAMP-1"))
            self.assertEqual(ref["status"], "storyboard_review")
            self.assertEqual(svc.calls[0], ("create", "Acme"))
            req = svc.last_request
            self.assertEqual((req.language, req.aspect_ratio, req.target_seconds, req.with_voiceover, req.with_subtitles,
                              req.campaign), ("Bangla", "1:1", 20.0, False, True, "CAMP-1"))

    def test_other_companys_name_is_never_used(self):
        with api(company="Acme") as (mod, svc, *_):
            with self.assertRaises(TypeError):
                mod.create_storyboard(**good(company="Other"))

    def test_people_without_a_role_are_refused_before_anything_runs(self):
        with api(roles=NOBODY) as (mod, svc, *_):
            with self.assertRaises(FrappeThrow):
                mod.create_storyboard(**good())
            self.assertEqual(svc.calls, [])

    def test_plain_validation_messages(self):
        bad = ({"brief": "hi"}, {"brief": "x" * 4001}, {"brief": "ok ad", "language": "Klingon"},
               {"brief": "ok ad", "aspect_ratio": "1.91:1"}, {"brief": "ok ad", "target_seconds": 3},
               {"brief": "ok ad", "target_seconds": 61}, {"brief": "ok ad", "target_seconds": "long"},
               {"brief": "ok ad", "budget_limit": "-1"}, {"brief": "ok ad", "campaign": "bad/../name"},
               {"brief": "ok ad", "reference_asset_ids": json.dumps(["a"] * 7)})
        with api() as (mod, svc, *_):
            for kwargs in bad:
                with self.assertRaises(FrappeThrow) as cm:
                    mod.create_storyboard(**kwargs)
                text = cm.exception.message
                self.assertNotRegex(text, r"pydantic|Literal|validation error|Traceback", str(kwargs))
            self.assertEqual(svc.calls, [])

    def test_service_errors_show_only_the_plain_text(self):
        svc = FakeVideoService()
        svc.fail = ProviderUnavailable("The video service is busy.", detail="HTTP 503 secret-key-123")
        with api(video=svc) as (mod, *_):
            with self.assertRaises(FrappeThrow) as cm:
                mod.create_storyboard(**good())
            self.assertEqual(cm.exception.message, "The video service is busy.")
            self.assertNotIn("503", cm.exception.message)


class ReadAndWriteTests(unittest.TestCase):
    def make(self, mod):
        return mod.create_storyboard(**good())["job_id"]

    def test_storyboard_has_total_seconds_and_no_extras(self):
        with api() as (mod, *_):
            job = self.make(mod)
            board = mod.get_storyboard(job)
            self.assertEqual(board["total_seconds"], 10.0)
            self.assertEqual(len(board["scenes"]), 2)

    def test_job_view_keeps_only_plain_fields(self):
        with api() as (mod, *_):
            view = mod.get_job(self.make(mod))
            blob = json.dumps(view)
            for word in ("SECRET", "signed.example", "provider_", "internal_token", "503"):
                self.assertNotIn(word, blob)
            self.assertEqual([s["status"] for s in view["scenes"]], ["done", "failed"])

    def test_another_company_cannot_see_or_change_a_job(self):
        svc = FakeVideoService()
        with api(video=svc, company="Acme") as (mod, *_):
            job = self.make(mod)
        with api(video=svc, company="Other", roles=ADMIN) as (mod, *_):
            for call in (lambda: mod.get_job(job), lambda: mod.get_storyboard(job), lambda: mod.cancel_job(job),
                         lambda: mod.approve_storyboard(job), lambda: mod.retry_scene(job, 2)):
                with self.assertRaises(FrappeThrow) as cm:
                    call()
                self.assertEqual(cm.exception.exc.__name__, "PermissionError")
            self.assertEqual(svc.approved, [])

    def test_job_ids_are_checked(self):
        with api() as (mod, *_):
            for bad in ("", "../x", "a" * 200):
                with self.assertRaises(FrappeThrow):
                    mod.get_job(bad)

    def test_cancel_is_for_users(self):
        with api(roles=USER) as (mod, svc, *_):
            job = self.make(mod)
            self.assertEqual(mod.cancel_job(job)["status"], "cancelled")


class SpendApprovalTests(unittest.TestCase):
    EDIT = {"title": "Ad", "language": "English", "aspect_ratio": "9:16",
            "scenes": [{"no": 1, "visual_prompt": "New look", "narration": "Hi", "seconds": 6}]}

    def test_a_plain_user_cannot_approve_or_retry(self):
        svc = FakeVideoService()
        with api(video=svc, roles=USER) as (mod, *_):
            job = mod.create_storyboard(**good())["job_id"]
            for call in (lambda: mod.approve_storyboard(job), lambda: mod.retry_scene(job, 2)):
                with self.assertRaises(FrappeThrow) as cm:
                    call()
                self.assertIn("admin or manager", cm.exception.message)
            self.assertEqual(svc.approved, [])
            self.assertEqual([c for c in svc.calls if c[0] in ("approve", "retry")], [])

    def test_a_manager_can_approve_with_edits_which_are_validated(self):
        svc = FakeVideoService()
        with api(video=svc, roles=MANAGER) as (mod, *_):
            job = mod.create_storyboard(**good())["job_id"]
            ref = mod.approve_storyboard(job, json.dumps(self.EDIT))
            self.assertEqual(ref["status"], "generating_scenes")
            self.assertEqual(svc.approved[0][1].scenes[0].visual_prompt, "New look")

    def test_bad_edits_are_refused_before_the_service(self):
        svc = FakeVideoService()
        with api(video=svc, roles=ADMIN) as (mod, *_):
            job = mod.create_storyboard(**good())["job_id"]
            too_long = dict(self.EDIT, scenes=[{"no": i, "visual_prompt": "abc", "seconds": 10} for i in range(1, 8)])
            gaps = dict(self.EDIT, scenes=[{"no": 2, "visual_prompt": "abc", "seconds": 5}])
            zero = dict(self.EDIT, scenes=[{"no": 1, "visual_prompt": "abc", "seconds": 0}])
            many = dict(self.EDIT, scenes=[{"no": i, "visual_prompt": "abc", "seconds": 1} for i in range(1, 14)])
            for bad in (too_long, gaps, zero, many, "not json", "[1]"):
                with self.assertRaises(FrappeThrow):
                    mod.approve_storyboard(job, bad if isinstance(bad, str) else json.dumps(bad))
            self.assertEqual(svc.approved, [])

    def test_approving_without_edits_passes_none(self):
        svc = FakeVideoService()
        with api(video=svc, roles=MANAGER) as (mod, *_):
            job = mod.create_storyboard(**good())["job_id"]
            mod.approve_storyboard(job)
            self.assertIsNone(svc.approved[0][1])

    def test_retry_scene_number_is_checked(self):
        with api(roles=MANAGER) as (mod, svc, *_):
            job = mod.create_storyboard(**good())["job_id"]
            for bad in (0, -1, "x", 99):
                with self.assertRaises(FrappeThrow):
                    mod.retry_scene(job, bad)
            mod.retry_scene(job, 2)
            self.assertEqual(svc.retried, (job, 2))
            with self.assertRaises(FrappeThrow) as cm:
                mod.retry_scene(job, 1)
            self.assertIn("nothing to try again", cm.exception.message)


class ListTests(unittest.TestCase):
    def test_only_videos_are_listed_without_drive_ids_and_only_for_this_company(self):
        with api() as (mod, _svc, media, _s):
            media.add_video("V1", status="approved")
            media.add_video("V2")
            media.add_asset("Acme", "P1")
            media.add_video("V3", status="approved", company="Other")
            rows = mod.list_videos()
            self.assertEqual(sorted(r["name"] for r in rows), ["V1", "V2"])
            self.assertNotIn("drive_file_id", json.dumps(rows))
            self.assertNotIn("DRIVEID", json.dumps(rows))
            only = mod.list_videos(approval_status="approved")
            self.assertEqual([r["name"] for r in only], ["V1"])

    def test_bad_filters_and_limits(self):
        with api() as (mod, _svc, media, _s):
            for _i in range(3):
                media.add_video(f"V{_i}")
            with self.assertRaises(FrappeThrow):
                mod.list_videos(approval_status="bogus")
            self.assertEqual(len(mod.list_videos(limit=2)), 2)
            self.assertEqual(len(mod.list_videos(limit="x")), 3)

    def test_unauthorised_people_see_nothing(self):
        with api(roles=NOBODY) as (mod, _svc, media, _s):
            media.add_video("V1")
            with self.assertRaises(FrappeThrow):
                mod.list_videos()


class FinishedVideoApprovalTests(unittest.TestCase):
    """A finished video is approved through the existing media endpoint, not a second copy."""

    def test_the_media_decision_endpoint_handles_video_assets_for_managers_only(self):
        with api(roles=MANAGER) as (mod, _svc, media, _s):
            import reckon_sales_agent.api_v1_media as media_mod
            media.add_video("V1")
            view = media_mod.decide_approval("V1", 1, "approve")
            self.assertEqual(view["approval_status"], "approved")
            self.assertNotIn("drive_file_id", view)
        with api(roles=USER) as (mod, _svc, media, _s):
            import reckon_sales_agent.api_v1_media as media_mod
            media.add_video("V1")
            with self.assertRaises(FrappeThrow):
                media_mod.decide_approval("V1", 1, "approve")
        self.assertFalse(hasattr(mod, "decide_approval"))


if __name__ == "__main__":
    unittest.main()
