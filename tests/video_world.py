"""In-memory world for the video tests: the Phase 3 world plus a video repo, fake FFmpeg runner and fake providers.

Like the Phase 3 repo, every call from a thread other than the one that built it is recorded as a violation.
"""

from __future__ import annotations

import time

from media_world import World, new_name

from reckon_sales_agent.media.skills import SkillRegistry
from reckon_sales_agent.media.video.fake_runner import FakeRunner
from reckon_sales_agent.media.video.ffmpeg import Assembler, FFmpegConfig, MemoryRenderLock
from reckon_sales_agent.media.video.service import VideoSettings, VideoStudioService
from reckon_sales_agent.media.video.state import can_move, can_move_scene
from reckon_sales_agent.providers.stt_fake import FakeSTTProvider
from reckon_sales_agent.providers.tts_fake import FakeTTSProvider
from reckon_sales_agent.providers.video_fake import FakeVideoProvider


class MemVideoRepo:
    def __init__(self, owner_repo):
        self.base = owner_repo
        self.jobs: dict[str, dict] = {}
        self.scene_rows: dict[str, dict] = {}

    def _use(self, what):
        self.base._use("video." + what)

    def create_job(self, fields):
        self._use("create_job")
        name = new_name("vgj")
        self.jobs[name] = {"name": name, "modified": time.time(), "creation": "2026-12-09 10:00:00", **fields}
        return name

    def get_job(self, name):
        self._use("get_job")
        row = self.jobs.get(name)
        return dict(row) if row else None

    def update_job(self, name, **fields):
        self._use("update_job")
        row = self.jobs[name]
        if "status" in fields and not can_move(row["status"], fields["status"]):
            raise ValueError(f"video job {row['status']} -> {fields['status']}")
        row.update(fields)
        row["modified"] = time.time()

    def find_job_by_key(self, company, key):
        self._use("find_job_by_key")
        return next((r["name"] for r in self.jobs.values() if r["company"] == company and r.get("idempotency_key") == key), None)

    def stale_jobs(self, statuses, older_than_epoch):
        self._use("stale_jobs")
        return [dict(r) for r in self.jobs.values() if r["status"] in statuses and r["modified"] < older_than_epoch]

    def active_jobs(self, company, statuses):
        self._use("active_jobs")
        return [dict(r) for r in self.jobs.values() if r["company"] == company and r["status"] in statuses]

    def create_scene(self, fields):
        self._use("create_scene")
        if any(r["video_job"] == fields["video_job"] and r["scene_no"] == fields["scene_no"] for r in self.scene_rows.values()):
            raise ValueError("duplicate scene")
        name = new_name("vsc")
        self.scene_rows[name] = {"name": name, "cost": 0, "clip_file": "", **fields}
        return name

    def scenes(self, job):
        self._use("scenes")
        return [dict(r) for r in self.scene_rows.values() if r["video_job"] == job]

    def update_scene(self, name, **fields):
        self._use("update_scene")
        row = self.scene_rows[name]
        if "status" in fields and not can_move_scene(row["status"], fields["status"]):
            raise ValueError(f"scene {row['status']} -> {fields['status']}")
        row.update(fields)


class VideoBook:
    """Hands out fake adapters per registry entry key, with scripted failures: ``failures['fake/fake-video-1'] = [...]``."""

    def __init__(self):
        self.failures: dict[str, list[Exception]] = {}
        self.calls: list[str] = []
        self.made = []

    def __call__(self, entry):
        self.calls.append(entry.key)
        fails = self.failures.setdefault(entry.key, [])
        cap = entry.capability.value
        if cap == "video":
            p = FakeVideoProvider(entry.spec.model, entry.unit_price(), fails)
        elif cap == "tts":
            p = FakeTTSProvider(entry.spec.model, entry.unit_price(), entry.languages, fails)
        else:
            p = FakeSTTProvider(entry.spec.model, entry.unit_price(), entry.languages, fails)
        p.fail_with = fails                  # shared list: a scripted failure fires once, across adapter instances
        self.made.append(p)
        return p


class VideoWorld(World):
    def __init__(self, companies=("acme", "beta"), video_price=0.0, **kw):
        super().__init__(companies, allow_fake=True, **kw)
        self.vrepo = MemVideoRepo(self.repo)
        self.runner = FakeRunner()
        self.lock = MemoryRenderLock(lambda: self.now)
        self.vbook = VideoBook()
        self.vqueue: list[tuple[str, str]] = []
        self.preflight_error: Exception | None = None
        self.cfg = FFmpegConfig("/fake/ffmpeg", "/fake/ffprobe")
        self.video_price = video_price
        if video_price:
            self.repo.registry = [{"capability": "video", "provider": "fake", "model": "fake-video-1",
                                   "unit_price": video_price, "tier": "economy", "languages": "English\nBangla"}]
        self.vsvc = VideoStudioService(
            self.vrepo, self.repo, self.checks, self.budget, self.storage, self.workspaces, self.vbook, SkillRegistry(),
            lambda job, kind: self.vqueue.append((job, kind)),
            lambda workdir: Assembler(self.cfg, self.runner, self.lock, workdir),
            preflight=self._preflight, settings=VideoSettings(allow_fake=True), now=lambda: self.now,
            log_error=lambda title, exc: self.errors.append((title, type(exc).__name__)))

    def _preflight(self):
        if self.preflight_error:
            raise self.preflight_error

    def run_video_queue(self):
        done = []
        while self.vqueue:
            job, _kind = self.vqueue.pop(0)
            done.append((job, self.vsvc.run_job(job)))
        return done
