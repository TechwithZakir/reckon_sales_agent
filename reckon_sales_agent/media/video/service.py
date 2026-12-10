"""VideoService (contracts.md section 13): storyboard, approval-gated scene spend, voice, subtitles, FFmpeg assembly,
quality checks and review. Mirrors ``media/service.py`` (Phase 3) and reuses its approval and Drive machinery.

Flow: ``create_storyboard`` (text only, free) -> person approves the storyboard (``approve_storyboard`` reserves every cost
line and queues the worker) -> ``run_job`` (scenes, voice, subtitles, assembly, checks) -> the final file becomes a Media
Asset revision on a paired Media Generation Job in ``needs_review``. The person's decision on that revision goes through
``MediaStudioService.decide_approval`` (a failed check blocks approval), which uploads to Drive with
``storage.pipeline.run_drive_stages`` and its ``_commit_metadata`` callback, then the workspace is cleaned.

Threading: everything runs on the caller's thread (request or RQ worker). No thread is started and no Frappe access
happens elsewhere. The Company always comes from the server; the worker re-checks Company, permission, entitlement and
the budget reservation before spending anything. Scene clips, voice and subtitle text live only in the job's temporary
workspace (deleted with it); the database holds metadata and counts, never media bytes or subtitle text.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from reckon_sales_agent.contracts.errors import (
    BudgetExceeded,
    PermissionDenied,
    ProviderRejected,
    ProviderUnavailable,
    SalesAgentError,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.contracts.providers import ProviderCapability
from reckon_sales_agent.contracts.video import Storyboard, VideoJobRef, VideoRequest
from reckon_sales_agent.media import budget as bud
from reckon_sales_agent.media.brand import BrandRules, banned_claims_in
from reckon_sales_agent.media.ports import MediaChecks, MediaRepo
from reckon_sales_agent.media.prompting import JsonLLM, clean
from reckon_sales_agent.media.skills import SkillRegistry
from reckon_sales_agent.media.video import cost as vcost
from reckon_sales_agent.media.video import storyboard as sb
from reckon_sales_agent.media.video import subtitles as subs
from reckon_sales_agent.media.video.ffmpeg import DIMENSIONS, Assembler, AssemblyPlan, RenderBusy
from reckon_sales_agent.media.video.ports import VideoRepo
from reckon_sales_agent.media.video.quality import Expected, check_video
from reckon_sales_agent.media.video.state import RUNNING, can_move
from reckon_sales_agent.providers.media.base import MAX_REFERENCE_BYTES
from reckon_sales_agent.providers.media.routing import next_fallback
from reckon_sales_agent.providers.video_registry import (
    VideoModelEntry,
    VideoRouteRequest,
    merge_video_registry,
    route_video,
)
from reckon_sales_agent.storage import schema as s
from reckon_sales_agent.storage.pipeline import advance, fail

GENERIC_ERROR = "Something went wrong while creating the video. Please try again."
MAX_SCENE_ATTEMPTS = 3
MAX_CLIP_BYTES = 80 * 1024 * 1024
MAX_RESUMES = 2
MAX_REFERENCES = 6


@dataclass
class VideoSettings:
    default_monthly_budget: float = bud.DEFAULT_MONTHLY_BUDGET
    allow_fake: bool = False
    stale_running_seconds: int = 3600
    stale_queued_seconds: int = 300


def _lines(text: str | None) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


class VideoStudioService:
    def __init__(self, repo: VideoRepo, media: MediaRepo, checks: MediaChecks, budget_store: bud.BudgetStore, storage,
                 workspaces, provider_factory: Callable[[VideoModelEntry], Any], skills: SkillRegistry,
                 enqueue: Callable[[str, str], None], assembler_factory: Callable[[Path], Assembler],
                 *, preflight: Callable[[], None] | None = None, llm: JsonLLM | None = None,
                 settings: VideoSettings | None = None, now: Callable[[], float] = time.time,
                 log_error: Callable[[str, Exception], None] | None = None):
        self.repo, self.media, self.checks, self.budget_store = repo, media, checks, budget_store
        self.storage, self.workspaces, self.provider_factory = storage, workspaces, provider_factory
        self.skills, self._enqueue, self.assembler_factory = skills, enqueue, assembler_factory
        self.preflight, self.llm = preflight or (lambda: None), llm
        self.settings, self.now = settings or VideoSettings(), now
        self._log_error = log_error or (lambda title, exc: None)

    # ------------------------------------------------------------------ guards and lookups

    def _guard(self, company: str, user: str, action: str) -> None:
        if not company or not user:
            raise PermissionDenied("Choose a company first.", "company or user missing")
        if not self.checks.company_active(company):
            raise PermissionDenied("This company is not active.", "company inactive")
        if not self.checks.entitled(company):
            raise PermissionDenied("The Sales Agent subscription is not active.", "not entitled")
        if not self.checks.user_can(company, user, action):
            raise PermissionDenied("You do not have permission to do this.", f"{user} cannot {action}")

    def _job(self, company: str, job_id: str) -> dict:
        job = self.repo.get_job(job_id) if job_id else None
        if not job or job["company"] != company:
            raise PermissionDenied("That video cannot be found.", f"{job_id} not in {company}")
        return job

    def _brand(self, company: str) -> tuple[BrandRules | None, dict]:
        row = self.media.brand(company) or {}
        if not row:
            return None, {}
        try:
            rules = BrandRules(colours=_lines(row.get("colours")), tone=row.get("tone") or "",
                               do=_lines(row.get("do_rules")), dont=_lines(row.get("dont_rules")),
                               banned_claims=_lines(row.get("banned_claims")),
                               logo_required=bool(row.get("logo_required")),
                               logo_drive_file_id=row.get("logo_drive_file_id") or "")
        except ValueError:
            rules = None
        return rules, row

    def _period(self) -> str:
        return time.strftime("%Y-%m", time.gmtime(self.now()))

    def _route(self, company: str, capability: ProviderCapability, tier: str, language: str, brand: dict,
               max_unit_price: float | None = None):
        listed = [p.lower() for p in _lines(brand.get("allowed_providers"))]
        return route_video(merge_video_registry(self.media.registry_rows()), VideoRouteRequest(
            company=company, capability=capability, tier=tier, language=language, max_unit_price=max_unit_price,
            allowed_providers=frozenset(listed) if listed else None, allow_fake=self.settings.allow_fake,
            allow_cross_retention=bool(brand.get("allow_cross_retention"))))

    def _plan(self, company: str, board: Storyboard, tier: str, with_voice: bool, with_subs: bool, brand: dict,
              budget_limit: float | None) -> tuple[vcost.CostPlan, dict[str, str]]:
        seconds = sb.total_seconds(board)
        cap = (float(budget_limit) / seconds) if budget_limit else None
        video = self._route(company, ProviderCapability.VIDEO, tier, board.language, brand, cap).primary
        tts = stt = None
        if with_voice and vcost.narration_chars(board):
            tts = self._route(company, ProviderCapability.TTS, tier, board.language, brand).primary
            if with_subs:
                try:
                    stt = self._route(company, ProviderCapability.STT, tier, board.language, brand).primary
                except SalesAgentError:
                    stt = None                # subtitles then use the narration timing: free
        models = {"video_model": video.key, "voice_model": tts.key if tts else "", "stt_model": stt.key if stt else ""}
        return vcost.plan_cost(board, video, tts, stt), models

    def _check_references(self, company: str, names: list[str]) -> list[str]:
        out = []
        for name in dict.fromkeys(names):
            asset = self.media.get_asset(name) if name else None
            if not asset or asset["company"] != company:
                raise PermissionDenied("That reference picture cannot be found.", f"{name} not in {company}")
            if not self._latest_stored(asset["name"]):
                raise ValidationFailed("A reference picture is not saved in Google Drive yet.", f"{name} not stored")
            out.append(asset["name"])
        if len(out) > MAX_REFERENCES:
            raise ValidationFailed(f"Use at most {MAX_REFERENCES} reference pictures.", "too many references")
        return out

    def _latest_stored(self, asset: str) -> dict | None:
        for row in sorted(self.media.revisions(asset), key=lambda r: r["revision"], reverse=True):
            if row.get("drive_file_id"):
                return row
        return None

    # ------------------------------------------------------------------ storyboard (free)

    def create_storyboard(self, company: str, user: str, request: VideoRequest) -> VideoJobRef:
        self._guard(company, user, "create")
        campaign = self._campaign(request.campaign)
        with self.budget_store.lock(company):
            if request.idempotency_key:
                existing = self.repo.find_job_by_key(company, request.idempotency_key)
                if existing:
                    return self._ref(self._job(company, existing))
            references = self._check_references(company, request.reference_asset_ids)
            rules, brand = self._brand(company)
            result = sb.create_storyboard(self.skills, request, rules, self.llm)
            plan, models = self._plan(company, result.storyboard, request.provider_tier, request.with_voiceover,
                                      request.with_subtitles, brand, request.budget_limit)
            if request.budget_limit is not None and plan.total > float(request.budget_limit) + 1e-9:
                raise BudgetExceeded("The estimated cost is above the spending limit you set.", "request limit")
            trace = uuid.uuid4().hex
            name = self.repo.create_job({
                "company": company, "requested_by": user, "status": "storyboard_review",
                "campaign": campaign if request.campaign else "", "language": request.language,
                "aspect_ratio": request.aspect_ratio, "provider_tier": request.provider_tier,
                "target_seconds": request.target_seconds, "with_voiceover": int(request.with_voiceover),
                "with_subtitles": int(request.with_subtitles), "budget_limit": request.budget_limit or 0,
                "brief": clean(request.brief, 4000), "reference_assets": "\n".join(references),
                "storyboard": result.storyboard.model_dump_json(), "estimated_cost": plan.total,
                "skill_pins": result.skill_pin, "idempotency_key": request.idempotency_key or "", "trace_id": trace,
                "message": "Check the plan, then approve it to start creating scenes.", **models})
            self.media.commit()
            return VideoJobRef(job_id=name, status="storyboard_review", estimated_cost=plan.total, trace_id=trace)

    @staticmethod
    def _campaign(value: str | None) -> str:
        from reckon_sales_agent.media.service import MediaStudioService

        return MediaStudioService._campaign(value)

    def _board(self, job: dict) -> Storyboard:
        return Storyboard.model_validate_json(job["storyboard"])

    def get_storyboard(self, company: str, user: str, job_id: str) -> Storyboard:
        self._guard(company, user, "view")
        return self._board(self._job(company, job_id))

    def _ref(self, job: dict) -> VideoJobRef:
        return VideoJobRef(job_id=job["name"], status=self._status(job),
                           estimated_cost=float(job.get("estimated_cost") or 0), trace_id=job.get("trace_id") or "")

    # ------------------------------------------------------------------ approve the storyboard: releases the spend

    def approve_storyboard(self, company: str, user: str, job_id: str,
                           storyboard: Storyboard | None = None) -> VideoJobRef:
        self._guard(company, user, "approve")
        job = self._job(company, job_id)
        if job["status"] != "storyboard_review":
            return self._ref(job)                         # idempotent: a second click changes nothing
        rules, brand = self._brand(company)
        board = self._board(job)
        if storyboard is not None:
            board = sb.validate_edit(board, storyboard, lambda b: self._brand_check(b, rules))
        else:
            self._brand_check(board, rules)
        self.preflight()                                  # FFmpeg ready before any money is reserved
        limit = float(job.get("budget_limit") or 0) or None
        plan, models = self._plan(company, board, job["provider_tier"], bool(job["with_voiceover"]),
                                  bool(job["with_subtitles"]), brand, limit)
        monthly = float(brand.get("monthly_media_budget") or 0) or self.settings.default_monthly_budget
        period = self._period()
        keys = vcost.reserve_plan(self.budget_store, company, job_id, period, plan, monthly, limit)
        try:
            for scene in board.scenes:
                self.repo.create_scene({"company": company, "video_job": job_id, "scene_no": scene.no,
                                        "status": "pending", "seconds": scene.seconds,
                                        "visual_prompt": scene.visual_prompt, "narration": scene.narration,
                                        "attempts": 0, "usage": keys[f"scene-{scene.no}"]})
            self.repo.update_job(job_id, status="queued", storyboard=board.model_dump_json(),
                                 estimated_cost=plan.total, usage_keys=json.dumps(keys), budget_period=period,
                                 message="Waiting to start.", **models)
        except Exception:
            vcost.release_unbilled(self.budget_store, company, job_id, period)
            raise
        self.media.commit()
        self._enqueue(job_id, "run")
        return self._ref(self._job(company, job_id))

    @staticmethod
    def _brand_check(board: Storyboard, rules: BrandRules | None) -> None:
        text = " ".join(f"{x.narration} {x.visual_prompt}" for x in board.scenes) + " " + board.title
        hits = banned_claims_in(text, rules)
        if hits:
            raise ValidationFailed("The plan uses a claim your brand rules forbid: " + "; ".join(hits[:3]) + ".",
                                   "banned claim in storyboard")

    # ------------------------------------------------------------------ read

    def _media_job(self, job: dict) -> dict | None:
        return self.media.get_job(job["media_job"]) if job.get("media_job") else None

    def _status(self, job: dict) -> str:
        """After review the final states live on the paired media job (approval, Drive upload, rejection)."""
        final = self._media_job(job) if job["status"] in ("needs_review", "uploading") else None
        if final and final["status"] in ("uploading", "completed", "cancelled", "failed", "needs_review"):
            return final["status"]
        return job["status"]

    def _progress(self, job: dict, scenes: list[dict]) -> int:
        status = self._status(job)
        if status in ("needs_review", "uploading", "completed"):
            return 100
        if status in ("storyboard_review", "cancelled"):
            return 0
        done = sum(1 for x in scenes if x["status"] == "done")
        base = 10 + (60 * done // max(len(scenes), 1))
        return min(base + {"voice": 10, "assembling": 20, "quality_check": 25}.get(status, 0), 95)

    def get_job(self, company: str, user: str, job_id: str) -> dict:
        self._guard(company, user, "view")
        job = self._job(company, job_id)
        scenes = self.repo.scenes(job_id)
        board = self._board(job)
        final = self._media_job(job)
        report = vcost.drift_report(self.budget_store, company, job_id, job.get("budget_period") or self._period())
        notes = [n for n in (job.get("quality_notes") or "").splitlines() if n]
        return {
            "job_id": job["name"], "name": job["name"], "status": self._status(job),
            "campaign": job.get("campaign") or None, "brief": job.get("brief"),
            "estimated_cost": float(job.get("estimated_cost") or 0), "actual_cost": report["actual"],
            "progress": self._progress(job, scenes),
            "message": job.get("error_message") or job.get("message") or "", "approval_required": True,
            "assets": [job["asset"]] if job.get("asset") else [], "asset": job.get("asset") or None,
            "revision": job.get("revision") or None, "total_seconds": sb.total_seconds(board),
            "language": job["language"], "aspect_ratio": job["aspect_ratio"], "trace_id": job.get("trace_id"),
            "created_at": str(job.get("creation") or ""), "modified_at": str(job.get("modified") or ""),
            "quality_status": job.get("quality_status"), "quality_notes": notes,
            "error_code": job.get("error_code") or None, "review_job": final["name"] if final else None,
            "cost_report": report,
            "scenes": [{"no": x["scene_no"], "status": x["status"], "seconds": x["seconds"],
                        "cost": float(x.get("cost") or 0), "attempts": x.get("attempts") or 0,
                        "message": x.get("error_message") or ""}
                       for x in sorted(scenes, key=lambda r: r["scene_no"])],
        }

    # ------------------------------------------------------------------ cancel

    def cancel_job(self, company: str, user: str, job_id: str) -> VideoJobRef:
        self._guard(company, user, "create")
        job = self._job(company, job_id)
        status = job["status"]
        if status in ("completed", "cancelled", "uploading"):
            return self._ref(job)
        final = self._media_job(job)
        if status == "needs_review" and final and final["status"] != "needs_review":
            return self._ref(job)                         # a decision is already recorded
        if status in RUNNING:
            self.repo.update_job(job_id, cancel_requested=1)          # the worker stops at its next check
        else:
            self._finish(job, "cancelled", "Cancelled.", "cancelled", discard=True)
        self.media.commit()
        return self._ref(self._job(company, job_id))

    def _finish(self, job: dict, status: str, message: str, code: str, *, discard: bool, detail: str = "") -> None:
        """End a job: free every unsettled reservation; cancelled ones also drop the draft and the workspace."""
        period = job.get("budget_period") or self._period()
        vcost.release_unbilled(self.budget_store, job["company"], job["name"], period)
        if status == "cancelled":
            for scene in self.repo.scenes(job["name"]):
                if scene["status"] in ("pending", "generating", "failed"):
                    self.repo.update_scene(scene["name"], status="cancelled")
        if discard:
            self._discard_final(job)
            proc = job.get("processing_job")
            if proc:
                self.workspaces.release(proc)
        self.repo.update_job(job["name"], status=status, error_code=code, error_message=message[:500],
                             message=message[:300], technical_detail=detail[:2000])

    def _discard_final(self, job: dict) -> None:
        if job.get("asset") and job.get("revision"):
            row = self.media.get_revision(job["asset"], job["revision"])
            if row and row["approval_status"] in ("draft", "pending_approval"):
                self.media.update_revision(job["asset"], job["revision"], approval_status="rejected")
                record = self.media.get_asset(job["asset"])
                if record and record["approval_status"] in ("draft", "pending_approval"):
                    self.media.update_asset(job["asset"], approval_status="rejected")
        final = self._media_job(job)
        if final and final["status"] == "needs_review":
            self.media.update_job(final["name"], status="cancelled", error_code="cancelled")
        proc = job.get("processing_job")
        if proc:
            store = self.media.processing_store()
            snap = store.load(proc)
            if snap and snap.status not in (s.COMPLETED, s.FAILED):
                fail(store, snap, SalesAgentError("Discarded.", "video cancelled", code="cancelled"))

    # ------------------------------------------------------------------ retry one scene

    def retry_scene(self, company: str, user: str, job_id: str, scene_no: int) -> VideoJobRef:
        self._guard(company, user, "approve")             # a retry can cost money: same role as approving the plan
        job = self._job(company, job_id)
        scene = next((x for x in self.repo.scenes(job_id) if x["scene_no"] == int(scene_no)), None)
        if job["status"] != "failed" or scene is None or scene["status"] != "failed":
            raise ValidationFailed("Only a scene that failed can be tried again.", "scene not failed")
        if (scene.get("attempts") or 0) >= MAX_SCENE_ATTEMPTS:
            raise ValidationFailed("This scene was tried too many times. Change the plan and start a new video.",
                                   "scene attempts exhausted")
        return self._requeue(company, job, scene)

    def retry_job(self, company: str, user: str, job_id: str) -> VideoJobRef:
        """Resume a job that failed after its scenes (voice or assembly). Finished scenes are not paid for again."""
        self._guard(company, user, "approve")
        job = self._job(company, job_id)
        if job["status"] != "failed" or any(x["status"] == "failed" for x in self.repo.scenes(job_id)):
            raise ValidationFailed("Nothing to try again for this video.", "not resumable")
        if (job.get("resume_count") or 0) > MAX_RESUMES:
            raise ValidationFailed("This video was tried too many times. Start a new one.", "resume limit")
        self.repo.update_job(job_id, resume_count=(job.get("resume_count") or 0) + 1)
        return self._requeue(company, job, None)

    def _requeue(self, company: str, job: dict, scene: dict | None) -> VideoJobRef:
        """Reserve what a resumed run needs (the failed scene, and any line freed by the failure), then queue it."""
        job_id = job["name"]
        self.preflight()
        board, keys = self._board(job), json.loads(job.get("usage_keys") or "{}")
        _rules, brand = self._brand(company)
        plan, _models = self._plan(company, board, job["provider_tier"], bool(job["with_voiceover"]),
                                   bool(job["with_subtitles"]), brand, float(job.get("budget_limit") or 0) or None)
        monthly = float(brand.get("monthly_media_budget") or 0) or self.settings.default_monthly_budget
        period = job.get("budget_period") or self._period()
        made: list[str] = []
        try:
            with self.budget_store.lock(company):
                if scene is not None:
                    key = f"scene-{scene['scene_no']}"
                    made.append(vcost.reserve_line(self.budget_store, company, job_id, period, plan.line(key),
                                                   monthly, (scene.get("attempts") or 0) + 1))
                    keys[key] = made[-1]
                for line in plan.lines:
                    row = self.budget_store.get(keys.get(line.key) or "")
                    if line.kind == "scene" or (row is not None and row.status != bud.RELEASED):
                        continue                                       # a reserved or settled line stays as it is
                    made.append(bud.reserve(self.budget_store, company, vcost.usage_key(job_id, line.key), period,
                                            line.provider, line.model, line.estimate, monthly))
                    keys[line.key] = made[-1]
        except Exception:
            for name in made:
                bud.release(self.budget_store, name)
            raise
        if scene is not None:
            self.repo.update_scene(scene["name"], status="pending", error_code="", error_message="",
                                   usage=keys[f"scene-{scene['scene_no']}"])
        self.repo.update_job(job_id, status="queued", usage_keys=json.dumps(keys), error_code="", error_message="",
                             technical_detail="", message="Trying again.", cancel_requested=0)
        self.media.commit()
        self._enqueue(job_id, "run")
        return self._ref(self._job(company, job_id))

    # ------------------------------------------------------------------ worker

    def run_job(self, job_id: str) -> str:
        """RQ worker. Idempotent: a duplicate or late run of a job that is not queued does nothing."""
        job = self.repo.get_job(job_id)
        if not job:
            return "missing"
        if job["status"] != "queued":
            return "skipped"
        try:
            self._guard(job["company"], job["requested_by"], "create")
            self._check_reservations(job)
            self.preflight()
        except SalesAgentError as exc:
            self._stop(job, exc)
            return "failed"
        if job.get("cancel_requested"):
            self._finish(job, "cancelled", "Cancelled.", "cancelled", discard=True)
            self.media.commit()
            return "cancelled"
        self.repo.update_job(job_id, status="generating_scenes", message="Creating the scenes.")
        self.media.commit()
        try:
            self._pipeline(self.repo.get_job(job_id))
        except RenderBusy as exc:
            self.repo.update_job(job_id, status="queued", message=exc.message_for_user)
            self.media.commit()
            return "waiting"
        except SalesAgentError as exc:
            cancelled = exc.code == "cancelled"
            self._stop(job, exc, status="cancelled" if cancelled else "failed", discard=cancelled)
            return "cancelled" if cancelled else "failed"
        except Exception as exc:  # noqa: BLE001
            self._log_error(f"Video job {job_id} failed", exc)
            unexpected = SalesAgentError(GENERIC_ERROR, type(exc).__name__, code="error")
            unexpected.technical_detail = f"unexpected {type(exc).__name__}"       # class only: no message text
            self._stop(job, unexpected)
            return "failed"
        return "needs_review"

    def _check_reservations(self, job: dict) -> None:
        keys = json.loads(job.get("usage_keys") or "{}")
        if not keys:
            raise BudgetExceeded("The video budget is no longer reserved.", "no reservations")
        for name in keys.values():
            row = self.budget_store.get(name)
            if row is None or row.company != job["company"] or row.status == bud.RELEASED:
                raise BudgetExceeded("The video budget is no longer reserved.", "reservation missing or released")

    def _stop(self, job: dict, exc: SalesAgentError, *, status: str = "failed", discard: bool = False) -> None:
        """A job ends without a usable result: say why, free unsettled reservations. The workspace stays for a scene
        retry unless the job was cancelled (the hourly cleanup removes it after the retention time)."""
        fresh = self.repo.get_job(job["name"]) or job
        if fresh["status"] not in ("completed", "cancelled"):
            self._finish(fresh, status, exc.message_for_user, exc.code, discard=discard,
                         detail=getattr(exc, "technical_detail", "") or "")
        self.media.commit()

    def _cancel_check(self, job_id: str) -> None:
        if (self.repo.get_job(job_id) or {}).get("cancel_requested"):
            raise SalesAgentError("Cancelled.", "cancel requested", code="cancelled")

    # -- the pipeline (re-entrant: finished steps are skipped by looking at scene status and workspace files)
    def _pipeline(self, job: dict) -> None:
        job_id, company = job["name"], job["company"]
        rules, brand = self._brand(company)
        board = self._board(job)
        proc = job.get("processing_job") or self.media.create_processing_job(company, f"video:{job_id}")
        if not job.get("processing_job"):
            self.repo.update_job(job_id, processing_job=proc)
            store = self.media.processing_store()
            advance(store, store.load(proc), s.GENERATING)
        workdir = self.workspaces.allocate(proc)
        keys = json.loads(job["usage_keys"])
        # scenes ---------------------------------------------------------------------------------------------
        failed = self._scenes(job, board, brand, proc, keys)
        if failed:
            first = failed[0]
            raise SalesAgentError(f"Scene {first[0]} could not be created: {first[1]} Retry that scene.",
                                  "scene failed", code="scene_failed")
        # voice and subtitles -------------------------------------------------------------------------------
        self.repo.update_job(job_id, status="voice", message="Adding the voiceover.")
        self.media.commit()
        self._cancel_check(job_id)
        voice_file, subtitle_file, subtitle_ok = self._voice(job, board, brand, proc, keys)
        # assembly ----------------------------------------------------------------------------------------------
        self.repo.update_job(job_id, status="assembling", message="Putting the video together.")
        self.media.commit()
        self._cancel_check(job_id)
        scenes = sorted(self.repo.scenes(job_id), key=lambda r: r["scene_no"])
        width, height = DIMENSIONS[board.aspect_ratio]
        output = f"video-{job_id}-r1.mp4"
        assembler = self.assembler_factory(workdir)
        assembler.assemble(AssemblyPlan(clips=[(x["clip_file"], float(x["seconds"])) for x in scenes], width=width,
                                        height=height, output=output, audio=voice_file, subtitles=subtitle_file),
                           job_id)
        if self.workspaces.size_bytes(proc) > self.workspaces.max_bytes:
            raise ValidationFailed("The video is too large to process.", "workspace size limit")
        # checks --------------------------------------------------------------------------------------------------
        self.repo.update_job(job_id, status="quality_check", message="Checking the video.")
        self.media.commit()
        probe = assembler.probe(output)
        loudness = assembler.loudness(output) if probe.has_audio else None
        wants_subs = bool(job["with_subtitles"]) and bool(voice_file)
        report = check_video(probe, Expected(
            seconds=sb.total_seconds(board), aspect_ratio=board.aspect_ratio, scene_count=len(board.scenes),
            scenes_done=sum(1 for x in scenes if x["status"] == "done"), with_voiceover=bool(voice_file),
            narration=" ".join(x.narration for x in board.scenes),
            visual_text=" ".join(x.visual_prompt for x in board.scenes), with_subtitles=wants_subs,
            subtitles_ok=bool(subtitle_file) and subtitle_ok), loudness, rules)
        self._record(job, report, probe, output, proc, voice_file, subtitle_file)

    # -- scenes
    def _scenes(self, job, board, brand, proc, keys) -> list[tuple[int, str]]:
        job_id, company = job["name"], job["company"]
        references = self._read_references(company, _lines(job.get("reference_assets")))
        problems: dict[int, str] = {}
        for scene in sorted(self.repo.scenes(job_id), key=lambda r: r["scene_no"]):
            if scene["status"] == "done" and scene.get("clip_file") \
                    and self.workspaces.file_path(proc, scene["clip_file"]).is_file():
                continue
            if scene["status"] == "failed":
                problems[scene["scene_no"]] = scene.get("error_message") or "It did not finish."
                continue                                   # waits for retry_scene; the other scenes still run
            self._cancel_check(job_id)
            try:
                self._one_scene(job, board, brand, proc, scene, references, keys)
            except SalesAgentError as exc:
                if exc.code == "cancelled" or (isinstance(exc, ProviderRejected)
                                               and exc.code in ("provider_not_configured", "provider_auth")):
                    raise                                  # cancelled, or a setup problem: stop everything
                self._scene_failed(scene, exc)
                problems[scene["scene_no"]] = exc.message_for_user
        return sorted(problems.items())

    def _one_scene(self, job, board, brand, proc, scene, references, keys) -> None:
        company, no = job["company"], scene["scene_no"]
        usage = keys[f"scene-{no}"]
        self.repo.update_scene(scene["name"], status="generating", attempts=(scene.get("attempts") or 0) + 1)
        self.media.commit()
        seconds = float(scene["seconds"])
        decision = self._route(company, ProviderCapability.VIDEO, job["provider_tier"], board.language, brand)
        entry, tried = decision.primary, []
        prompt = clean(scene["visual_prompt"], 1200)
        while True:
            provider = self.provider_factory(entry)
            try:
                data, _meta = provider.generate_scene(prompt, seconds, board.aspect_ratio, references)
                break
            except (ProviderUnavailable, Timeout, ProviderRejected) as exc:
                if isinstance(exc, ProviderRejected) and exc.code != "provider_auth":
                    raise
                tried.append(entry.key)
                step = next_fallback(decision, tried, exc.code)
                if step is None:
                    raise
                entry = step[0]
        if not isinstance(data, bytes | bytearray) or not data or len(data) > MAX_CLIP_BYTES:
            raise ProviderRejected("The video service did not return a usable scene. Please try again.",
                                   "unusable clip")
        name = f"scene-{no:02d}.mp4"
        self.workspaces.write(proc, name, [bytes(data)])
        price = round(entry.unit_price() * seconds, 6)
        vcost.settle_line(self.budget_store, usage, price, entry.spec.provider, entry.spec.model)
        self.repo.update_scene(scene["name"], status="done", clip_file=name, cost=price,
                               provider=entry.spec.provider, model=entry.spec.model, error_code="",
                               error_message="")
        self.media.commit()

    def _scene_failed(self, scene: dict, exc: SalesAgentError) -> None:
        row = self.budget_store.get(scene.get("usage") or "")
        if row is not None:
            bud.release(self.budget_store, row.name)          # only frees a still-reserved line
        self.repo.update_scene(scene["name"], status="failed", error_code=exc.code,
                               error_message=exc.message_for_user[:300])
        self.media.commit()

    def _read_references(self, company: str, names: list[str]) -> list[bytes]:
        blobs = []
        for name in names:
            asset = self.media.get_asset(name)
            if not asset or asset["company"] != company:
                raise PermissionDenied("That reference picture cannot be found.", f"{name} not in {company}")
            stored = self._latest_stored(name)
            if not stored:
                raise ValidationFailed("A reference picture is not saved in Google Drive.", f"{name} not stored")
            data, total = bytearray(), 0
            for chunk in self.storage.open_stream(company, stored["drive_file_id"]):
                total += len(chunk)
                if total > MAX_REFERENCE_BYTES:
                    raise ValidationFailed("A reference picture is too large.", "reference too large")
                data += chunk
            blobs.append(bytes(data))
        return blobs

    # -- voice and subtitles
    def _voice(self, job, board, brand, proc, keys) -> tuple[str | None, str | None, bool]:
        text = " ".join(x.narration.strip() for x in board.scenes if x.narration.strip())
        if not (job["with_voiceover"] and text):
            self._release_key(keys, "voice")
            self._release_key(keys, "stt")
            return None, None, True
        voice_file = job.get("voice_file") or ""
        if not (voice_file and self.workspaces.file_path(proc, voice_file).is_file()):
            voice_file = self._synthesize(job, board, brand, proc, text, keys)
            self.repo.update_job(job["name"], voice_file=voice_file)
            self.media.commit()
        if not job["with_subtitles"]:
            self._release_key(keys, "stt")
            return voice_file, None, True
        subtitle_file, ok = self._subtitles(job, board, brand, proc, voice_file, keys)
        return voice_file, subtitle_file, ok

    def _release_key(self, keys: dict, key: str) -> None:
        if key in keys:
            bud.release(self.budget_store, keys[key])

    def _synthesize(self, job, board, brand, proc, text, keys) -> str:
        decision = self._route(job["company"], ProviderCapability.TTS, job["provider_tier"], board.language, brand)
        entry, tried = decision.primary, []
        while True:
            provider = self.provider_factory(entry)
            try:
                data, meta = provider.synthesize(text, board.language)
                break
            except (ProviderUnavailable, Timeout, ProviderRejected) as exc:
                if isinstance(exc, ProviderRejected) and exc.code != "provider_auth":
                    raise
                tried.append(entry.key)
                step = next_fallback(decision, tried, exc.code)
                if step is None:
                    raise
                entry = step[0]
        if not data:
            raise ProviderUnavailable("The voice service returned no audio. Try again.", "empty audio")
        name = "voice.mp3" if (meta or {}).get("format") == "mp3" else "voice.wav"
        self.workspaces.write(proc, name, [bytes(data)])
        vcost.settle_line(self.budget_store, keys["voice"], round(entry.unit_price() * len(text), 6),
                          entry.spec.provider, entry.spec.model)
        return name

    def _subtitles(self, job, board, brand, proc, voice_file, keys) -> tuple[str | None, bool]:
        """Timed subtitles from the transcription; narration timing is the free fallback. Text stays in the workspace."""
        total = sb.total_seconds(board)
        segments: list[subs.Segment] = []
        row = self.budget_store.get(keys["stt"]) if "stt" in keys else None
        if row is not None and row.status == bud.RESERVED:
            try:
                entry = self._route(job["company"], ProviderCapability.STT, job["provider_tier"], board.language,
                                    brand).primary
                raw = self.provider_factory(entry).transcribe(
                    self.workspaces.file_path(proc, voice_file).read_bytes(), board.language)
                vcost.settle_line(self.budget_store, keys["stt"], round(entry.unit_price() * total / 60.0, 6),
                                  entry.spec.provider, entry.spec.model)
                segments = subs.fit_to_duration(subs.to_segments(raw), total)
                subs.validate_segments(segments, total)
            except SalesAgentError:
                segments = []
                self._release_key(keys, "stt")               # an unbilled failure; timing falls back to the plan
        if not segments:
            clock = 0.0
            for scene in sorted(board.scenes, key=lambda x: x.no):
                segments += subs.split_narration(scene.narration, clock, clock + scene.seconds)
                clock += scene.seconds
            try:
                subs.validate_segments(segments, total)
            except ValidationFailed:
                return None, False
        name = "subs.srt"
        self.workspaces.write(proc, name, [subs.to_srt(segments).encode("utf-8")])
        self.repo.update_job(job["name"], subtitle_file=name, subtitle_lines=len(segments))
        self.media.commit()
        return name, True

    # -- record the finished video as a reviewable asset
    def _record(self, job, report, probe, output, proc, voice_file, subtitle_file) -> None:
        job_id, company = job["name"], job["company"]
        period = job.get("budget_period") or self._period()
        digest, size = hashlib.sha256(), 0
        with open(self.workspaces.file_path(proc, output), "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
        sha = digest.hexdigest()
        intermediates = {x["clip_file"] for x in self.repo.scenes(job_id) if x.get("clip_file")}
        intermediates |= {n for n in (voice_file, subtitle_file) if n}
        for name in intermediates:                           # only the final file stays in the workspace
            self.workspaces.file_path(proc, name).unlink(missing_ok=True)
        self.media.set_processing_fields(proc, temp_file=output, mime_type="video/mp4", expected_sha256=sha)
        store = self.media.processing_store()
        snap = store.load(proc)
        advance(store, snap, s.TEMPORARY_OUTPUT)
        advance(store, snap, s.QUALITY_CHECK)
        status = "failed" if not report.passed else "needs_attention" if report.notes() else "passed"
        notes = "\n".join(report.notes())
        approval = "draft" if status == "failed" else "pending_approval"
        vcost.settle_rest(self.budget_store, company, job_id, period)
        actual = vcost.drift_report(self.budget_store, company, job_id, period)["actual"]
        provider, _, model = (job.get("video_model") or "").partition("/")
        media_job = self.media.create_job({
            "company": company, "requested_by": job["requested_by"], "campaign": job.get("campaign") or "",
            "asset_type": "video", "status": "queued", "language": job["language"],
            "aspect_ratio": job["aspect_ratio"], "provider_tier": job["provider_tier"], "brief": job.get("brief") or "",
            "estimated_cost": job["estimated_cost"], "actual_cost": actual, "processing_job": proc,
            "trace_id": job.get("trace_id") or "", "provider": provider, "model": model,
            "skill_pins": job.get("skill_pins") or ""})
        asset = self.media.create_asset({
            "company": company, "asset_type": "video", "campaign": job.get("campaign") or "", "filename": output,
            "mime_type": "video/mp4", "drive_file_id": "", "checksum_sha256": sha, "current_revision": 1,
            "approval_status": approval, "created_by_user": job["requested_by"], "group_job": "", "slide_no": 0})
        self.media.create_revision({
            "company": company, "asset": asset, "revision": 1, "approval_status": approval, "checksum_sha256": sha,
            "mime_type": "video/mp4", "size_bytes": size, "width": probe.width, "height": probe.height,
            "quality_status": status, "quality_notes": notes, "generation_job": media_job, "provider": provider,
            "model": model, "skill_pins": job.get("skill_pins") or "", "created_by_user": job["requested_by"]})
        for step in ("generating", "quality_check", "needs_review"):
            self.media.update_job(media_job, status=step)
        self.media.update_job(media_job, asset=asset, revision=1, quality_status=status, quality_notes=notes)
        self.repo.update_job(job_id, status="needs_review", asset=asset, revision=1, media_job=media_job,
                             quality_status=status, quality_notes=notes, actual_cost=actual,
                             message="Ready for your review." if status != "failed" else "The video failed a check.")
        self.media.commit()

    # ------------------------------------------------------------------ recovery (scheduler)

    def recover_stale(self) -> dict:
        """Jobs whose worker died. Queued ones are enqueued again (this also restarts a render that was waiting for the
        bench-wide lock). Stuck running ones restart a limited number of times, then fail and free their reservation."""
        now = self.now()
        out = {"requeued": 0, "resumed": 0, "failed": 0}
        for job in self.repo.stale_jobs(("queued",), now - self.settings.stale_queued_seconds):
            self._enqueue(job["name"], "run")
            out["requeued"] += 1
        for job in self.repo.stale_jobs(RUNNING, now - self.settings.stale_running_seconds):
            if (job.get("resume_count") or 0) < MAX_RESUMES and can_move(job["status"], "queued"):
                self.repo.update_job(job["name"], status="queued", resume_count=(job.get("resume_count") or 0) + 1,
                                     message="Restarting after an interruption.")
                self.media.commit()
                self._enqueue(job["name"], "run")
                out["resumed"] += 1
            else:
                self._stop(job, Timeout("The video took too long and was stopped. Please try again.", "stale job"))
                out["failed"] += 1
        return out


# --------------------------------------------------------------------------- Frappe wiring and entry points

def build_video_service() -> VideoStudioService:
    """The service wired to Frappe, Drive and the configured providers. Imports Frappe lazily."""
    from reckon_sales_agent.media.video.frappe_ports import build

    return build()


def run_video_job(video_job: str, kind: str = "run") -> None:
    """RQ job: ``frappe.enqueue("reckon_sales_agent.media.video.service.run_video_job", video_job=...)``."""
    build_video_service().run_job(video_job)


def sweep() -> None:
    """Scheduler job (the lead registers it in hooks.py, every few minutes): recover jobs whose worker died."""
    build_video_service().recover_stale()


__all__ = ["VideoStudioService", "VideoSettings", "build_video_service", "run_video_job", "sweep"]
