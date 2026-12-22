"""Frappe wiring of the video service (imports Frappe: not loaded by the pure unit tests).

All database access happens on the calling thread (the request or the RQ worker that owns the connection). Every read
filters by Company. Nothing here carries media bytes: rows hold metadata and workspace file names only.
"""

from __future__ import annotations

import os
import time
from datetime import datetime

import frappe

from reckon_sales_agent.contracts.errors import Timeout
from reckon_sales_agent.media import budget as bud
from reckon_sales_agent.media.frappe_ports import (
    FrappeBudgetStore,
    FrappeMediaChecks,
    FrappeMediaRepo,
    LazyStorage,
    _save,
)
from reckon_sales_agent.media.skills import SkillRegistry
from reckon_sales_agent.media.video.ffmpeg import (
    Assembler,
    FFmpegConfig,
    FrappeCacheRenderLock,
    SubprocessRunner,
    make_test_clip,
    resolve_binary,
)
from reckon_sales_agent.media.video.service import VideoSettings, VideoStudioService
from reckon_sales_agent.storage.frappe_adapters import workspace_manager

JOB, SCENE = "Video Generation Job", "Video Scene"
CATEGORY_BY_UNIT = {"second": "video_sec", "character": "tts_char", "minute": "stt_sec"}


class FrappeVideoRepo:
    def create_job(self, fields):
        doc = frappe.get_doc({"doctype": JOB, **fields})
        doc.insert(ignore_permissions=True)
        return doc.name

    def get_job(self, name):
        return frappe.db.get_value(JOB, name, "*", as_dict=True) if frappe.db.exists(JOB, name) else None

    def update_job(self, name, **fields):
        doc = frappe.get_doc(JOB, name)
        doc.update(fields)
        _save(doc)

    def find_job_by_key(self, company, key):
        return frappe.db.get_value(JOB, {"company": company, "idempotency_key": key}, "name")

    def stale_jobs(self, statuses, older_than_epoch):
        cutoff = datetime.fromtimestamp(older_than_epoch)
        return [dict(r) for r in frappe.get_all(
            JOB, filters={"status": ["in", list(statuses)], "modified": ["<", cutoff]}, fields=["*"],
            limit_page_length=100)]

    def active_jobs(self, company, statuses):
        return [dict(r) for r in frappe.get_all(
            JOB, filters={"company": company, "status": ["in", list(statuses)]}, fields=["name", "video_model", "status"],
            limit_page_length=50)]

    def create_scene(self, fields):
        doc = frappe.get_doc({"doctype": SCENE, **fields})
        doc.insert(ignore_permissions=True)
        return doc.name

    def scenes(self, job):
        return [dict(r) for r in frappe.get_all(SCENE, filters={"video_job": job}, fields=["*"],
                                                 order_by="scene_no asc")]

    def update_scene(self, name, **fields):
        doc = frappe.get_doc(SCENE, name)
        doc.update(fields)
        _save(doc)


class FrappeVideoBudgetStore(FrappeBudgetStore):
    """The Phase 3 ledger, with the usage category taken from the unit (second, character, minute)."""

    def add(self, row):
        name = super().add(row)
        frappe.db.set_value("Media Generation Usage", name, "category", CATEGORY_BY_UNIT.get(row.unit, "video_sec"))
        return name

    def update(self, name, **fields):
        if fields.get("unit") in CATEGORY_BY_UNIT:
            fields = {**fields}
            frappe.db.set_value("Media Generation Usage", name, "category", CATEGORY_BY_UNIT[fields["unit"]])
        super().update(name, **fields)


def enqueue(video_job: str, kind: str) -> None:
    frappe.enqueue("reckon_sales_agent.media.video.service.run_video_job", queue="long", timeout=1800,
                   enqueue_after_commit=True, job_id=f"rsa-video-{video_job}-{kind}", deduplicate=True,
                   video_job=video_job, kind=kind)


def _log_error(title: str, exc: Exception) -> None:
    frappe.log_error(title=title, message=type(exc).__name__)       # class name only: never an SDK message


def _ffmpeg_config() -> FFmpegConfig:
    conf = frappe.conf
    return FFmpegConfig(
        ffmpeg=resolve_binary(conf.get("rsa_ffmpeg_path"), "ffmpeg"),
        ffprobe=resolve_binary(conf.get("rsa_ffprobe_path"), "ffprobe"),
        timeout_seconds=float(conf.get("rsa_video_step_timeout_seconds") or 300),
        max_output_bytes=int(conf.get("rsa_video_max_output_bytes") or 150 * 1024 * 1024),
        threads=int(conf.get("rsa_video_ffmpeg_threads") or 1), nice=int(conf.get("rsa_video_nice") or 10),
        burn_subtitles=conf.get("rsa_video_burn_subtitles") not in (0, "0", False))


def _llm_factory(settings):
    """Per-Company AI writer: counted in the Company's AI quota; the fake writer only when fakes are allowed."""
    from reckon_sales_agent.constants import USAGE_AI
    from reckon_sales_agent.media.video.fake_llm import FakeStoryboardLLM
    from reckon_sales_agent.media.video.llm_port import llm_for_company
    from reckon_sales_agent.providers.factory import get_llm
    from reckon_sales_agent.usage import remaining, reserve

    def factory(company):
        return llm_for_company(company, get_llm=lambda c: get_llm(c, "video"), remaining=lambda c: remaining(c, USAGE_AI),
                               reserve=lambda c: (reserve(c, USAGE_AI, 1), frappe.db.commit()),
                               fake=FakeStoryboardLLM() if settings.allow_fake else None)

    return factory


def _runlog_for(company: str, run_doctype: str, run_name: str, user: str):
    from reckon_sales_agent.media import runlog_frappe

    return runlog_frappe.recorder_for(company, run_doctype, run_name, user)


def _notify_finished(run_doctype: str, run_name: str) -> None:
    from reckon_sales_agent.media import run_alerts

    run_alerts.queue_alert(run_doctype, run_name)


def _html_ready(settings: VideoSettings) -> tuple[bool, bool]:
    """(can draw animated slides, can draw Bangla). Needs the browser extra, a Chromium and FFmpeg; tests switch it on
    through ``rsa_video_html_fake`` (sandbox only, fake drawer)."""
    from reckon_sales_agent.providers.media.render_html_video import bangla_ready, renderer_ready

    if settings.allow_fake and frappe.conf.get("rsa_video_html_fake"):
        return True, True
    if frappe.conf.get("rsa_video_html_off"):
        return False, False
    try:
        _ffmpeg_config()
    except Exception:  # noqa: BLE001 - no FFmpeg: no animated slides
        return False, False
    ready = renderer_ready()
    return ready, ready and bangla_ready()


def _html_clip_maker(workspaces):
    """The animated-slide scene maker: waits for the bench's draw lock, draws the frames in Chromium, encodes with the
    isolated FFmpeg step, and always removes the frames."""
    from reckon_sales_agent.media.video.ffmpeg import encode_frames
    from reckon_sales_agent.media.video.html_clip import make_html_clip
    from reckon_sales_agent.providers.media.render_html_video import render_frames

    lock = FrappeCacheRenderLock()
    fake = bool(frappe.conf.get("rsa_media_allow_fake") and frappe.conf.get("rsa_video_html_fake"))

    def maker(prompt: str, seconds: float, aspect_ratio: str) -> bytes:
        if fake:
            from reckon_sales_agent.providers.video_fake import FAKE_SIZES, make_fake_clip

            width, height = FAKE_SIZES[aspect_ratio]
            return make_fake_clip(seconds, width, height, "html")
        cfg = _ffmpeg_config()
        runner = SubprocessRunner(cfg.nice)
        owner = f"html-{os.urandom(6).hex()}"
        waited = 0.0
        while not lock.acquire(owner, cfg.lock_ttl_seconds):
            if waited >= 600:
                raise Timeout("The server is busy drawing other videos. Please try again in a few minutes.",
                              "html draw lock wait")
            time.sleep(5)
            waited += 5
        try:
            return make_html_clip(prompt, seconds, aspect_ratio, render=render_frames,
                                  encode=lambda folder, fps, secs: encode_frames(cfg, runner, folder, fps, secs),
                                  workspaces=workspaces)
        finally:
            lock.release(owner)

    return maker


def build() -> VideoStudioService:
    from reckon_sales_agent.providers.media.keys import frappe_conf_get
    from reckon_sales_agent.providers.video_factory import build_video_provider

    conf = frappe.conf
    settings = VideoSettings(default_monthly_budget=float(conf.get("rsa_media_monthly_budget") or bud.DEFAULT_MONTHLY_BUDGET),
                             allow_fake=bool(conf.get("rsa_media_allow_fake")),
                             google_video_ready=bool(conf.get("rsa_google_ai_api_key")))
    html_ready, bangla_ok = _html_ready(settings)
    settings.html_video_ready, settings.html_bangla_ready = html_ready, bangla_ok
    real_media = settings.allow_fake and bool(conf.get("rsa_video_fake_real_media"))    # sandbox only
    use_fake_runner = settings.allow_fake and bool(conf.get("rsa_video_fake_ffmpeg")) and not real_media
    lock = FrappeCacheRenderLock()

    def assembler(workdir):
        if use_fake_runner:
            from reckon_sales_agent.media.video.fake_runner import FakeRunner

            cfg = FFmpegConfig(ffmpeg="/fake/ffmpeg", ffprobe="/fake/ffprobe")
            return Assembler(cfg, FakeRunner(), lock, workdir)
        cfg = _ffmpeg_config()
        return Assembler(cfg, SubprocessRunner(cfg.nice), lock, workdir)

    def preflight():
        if not use_fake_runner:
            _ffmpeg_config()                    # raises a plain error before any money is reserved or spent

    workspaces = workspace_manager()
    clip_maker = None
    if real_media:
        def clip_maker(seconds, width, height):
            cfg = _ffmpeg_config()
            return make_test_clip(cfg, SubprocessRunner(cfg.nice), workspaces, width, height, seconds)

    html_clip_maker = _html_clip_maker(workspaces) if html_ready else None

    return VideoStudioService(
        FrappeVideoRepo(), FrappeMediaRepo(), FrappeMediaChecks(), FrappeVideoBudgetStore(), LazyStorage(),
        workspaces, lambda entry: build_video_provider(
            entry, frappe_conf_get(), clip_maker=clip_maker, real_media=real_media, html_clip_maker=html_clip_maker),
        SkillRegistry(), enqueue, assembler, preflight=preflight, settings=settings, log_error=_log_error,
        llm_factory=_llm_factory(settings), runlog_for=_runlog_for, notify_finished=_notify_finished)
