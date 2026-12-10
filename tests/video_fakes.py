"""Fakes for the Video Studio API tests: reuses the Media Studio stubs and adds an in-memory VideoService.

No bench is needed. The stubs are installed only while the API modules are imported and called.
"""
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))

from media_fakes import ADMIN, MANAGER, NOBODY, USER, FakeMediaService, FrappeThrow, frappe_stub  # noqa: E402,F401

from reckon_sales_agent.contracts import MediaAssetView, PermissionDenied, ValidationFailed  # noqa: E402
from reckon_sales_agent.contracts.video import Scene, Storyboard, VideoJobRef, VideoRequest  # noqa: E402


class FakeVideoService:
    """Company-scoped, in-memory. Foreign jobs look missing, like the real one must."""

    def __init__(self):
        self.calls = []
        self.jobs = {}      # id -> {"company", "status", "board", ...}
        self.fail = None
        self.approved = []

    def _guard(self, what, company):
        self.calls.append((what, company))
        if self.fail:
            raise self.fail

    def _own(self, company, job_id):
        row = self.jobs.get(job_id)
        if not row or row["company"] != company:
            raise PermissionDenied("You do not have access to that record.")
        return row

    def create_storyboard(self, company, user, request: VideoRequest):
        self._guard("create", company)
        job = f"VJ-{len(self.jobs) + 1}"
        board = Storyboard(title="Ad", language=request.language, aspect_ratio=request.aspect_ratio,
                           scenes=[Scene(no=1, visual_prompt="A kitchen", narration="Hello", seconds=5),
                                   Scene(no=2, visual_prompt="A family", narration="Enjoy", seconds=5)])
        self.jobs[job] = {"company": company, "status": "storyboard_review", "board": board, "request": request}
        self.last_request = request
        return VideoJobRef(job_id=job, status="storyboard_review", estimated_cost=1.25, trace_id="t1")

    def get_storyboard(self, company, user, job_id):
        self._guard("get_storyboard", company)
        return self._own(company, job_id)["board"]

    def approve_storyboard(self, company, user, job_id, storyboard=None):
        self._guard("approve", company)
        row = self._own(company, job_id)
        if storyboard is not None:
            row["board"] = storyboard
        row["status"] = "generating_scenes"
        self.approved.append((job_id, storyboard))
        return VideoJobRef(job_id=job_id, status="generating_scenes", estimated_cost=1.25, trace_id="t2")

    def get_job(self, company, user, job_id):
        self._guard("get_job", company)
        row = self._own(company, job_id)
        return {"job_id": job_id, "status": row["status"], "brief": "Ad", "estimated_cost": 1.25,
                "internal_token": "SECRET", "provider_payload": {"key": "SECRET"},
                "scenes": [{"no": 1, "status": "done", "provider_url": "https://signed.example/x?sig=1"},
                           {"no": 2, "status": "failed", "message": "Try again.", "provider_error": "HTTP 503"}]}

    def cancel_job(self, company, user, job_id):
        self._guard("cancel", company)
        self._own(company, job_id)["status"] = "cancelled"
        return VideoJobRef(job_id=job_id, status="cancelled", trace_id="t3")

    def retry_scene(self, company, user, job_id, scene_no):
        self._guard("retry", company)
        self._own(company, job_id)
        if scene_no != 2:
            raise ValidationFailed("That scene did not fail, so there is nothing to try again.")
        self.retried = (job_id, scene_no)
        return VideoJobRef(job_id=job_id, status="generating_scenes", trace_id="t4")


class FakeVideoMediaService(FakeMediaService):
    """Media service that also holds video assets. ``asset_type`` is set without validation: the frozen media contract
    still lists only image and carousel (reported to the lead)."""

    def add_video(self, name, status="pending_approval", mime="video/mp4", filename="ad.mp4", data=b"0123456789",
                  company="Acme"):
        view = MediaAssetView.model_construct(
            name=name, asset_type="video", campaign=None, filename=filename, mime_type=mime,
            drive_file_id="DRIVEID-SECRET", revision=1, approval_status=status, quality_notes=[], created_by="u",
            created_at="2026-12-09", extra={})
        self.assets[name] = (company, view)
        self.files[name] = data

    def open_asset(self, company, user, asset):
        self._guard("open", company)
        self.get_asset(company, user, asset)
        data = self.files[asset]
        return iter([data[:4], data[4:7], data[7:]])


@contextmanager
def api(video=None, media=None, roles=USER, company="Acme", user="u@example.com", range_header=None):
    """Yield (video module, video service, media service, state) with stubs in place and seams pointed at the fakes."""
    state = {"roles": set(roles)}
    video = video or FakeVideoService()
    media = media or FakeVideoMediaService()
    stubs = frappe_stub(state)
    stubs["frappe"].request = SimpleNamespace(headers={"Range": range_header} if range_header else {})
    with patch.dict(sys.modules, stubs):
        for name in ("api_v1_media", "api_v1_video"):
            sys.modules.pop(f"reckon_sales_agent.{name}", None)
        import reckon_sales_agent.api_v1_media as media_mod
        import reckon_sales_agent.api_v1_video as mod

        stubs["frappe"].session.user = user
        with patch.object(media_mod, "default_media_service", lambda: media), \
                patch.object(media_mod, "_company", lambda: company), \
                patch.object(mod, "default_video_service", lambda: video):
            yield mod, video, media, state
    for name in ("api_v1_media", "api_v1_video"):
        sys.modules.pop(f"reckon_sales_agent.{name}", None)
