"""MediaService (contracts.md section 12): image and carousel generation, review, approval and retrieval.

Pipeline: brief -> skill prompt -> routed provider (explicit, logged fallback) -> temporary workspace -> automatic
quality checks -> needs_review. Approval uploads through ``storage.pipeline.run_drive_stages`` (verified Drive upload,
metadata commit, temp-file cleanup). Customer media is never stored outside Drive; the temporary file lives in the job
workspace only until the upload is verified.

Threading: everything here runs on the caller's thread (request or RQ worker); no thread is started and no DB access
happens elsewhere. The Company always comes from the server, never from the request; the worker re-checks Company,
permission, entitlement and the budget reservation before spending anything.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Literal

from reckon_sales_agent.contracts.errors import (
    BudgetExceeded,
    PermissionDenied,
    ProviderRejected,
    ProviderUnavailable,
    SalesAgentError,
    StorageNotConnected,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.contracts.media import MediaAssetView, MediaGenerationRequest, MediaJobRef
from reckon_sales_agent.media import brand_logo, imaging, runalert
from reckon_sales_agent.media import budget as bud
from reckon_sales_agent.media import runlog as rl
from reckon_sales_agent.media.approval import check_can_decide
from reckon_sales_agent.media.brand import (
    BrandRules,
    banned_claims_in,
    brand_summary,
    fake_only_warning,
    is_claude_drawn,
)
from reckon_sales_agent.media.carousel import DEFAULT_SLIDES, CarouselPlan, plan_carousel
from reckon_sales_agent.media.llm_skills import (
    VISION_NOTE,
    BrandOut,
    ComplianceOut,
    SkillRunner,
    SvgOut,
    deterministic_brand,
    plan_resizes,
)
from reckon_sales_agent.media.metrics import classify_provider_error
from reckon_sales_agent.media.pack import build_pack_manifest, slide_export_name
from reckon_sales_agent.media.ports import MediaChecks, MediaRepo
from reckon_sales_agent.media.prompting import JsonLLM, clean, deterministic_prompt, engineer_prompt
from reckon_sales_agent.media.quality import EXTENSIONS, INFO, Check, check_image, facts_of
from reckon_sales_agent.media.skills import SkillRegistry
from reckon_sales_agent.providers.media.base import MAX_REFERENCE_BYTES
from reckon_sales_agent.providers.media.registry import ImageModelEntry, merge_registry
from reckon_sales_agent.providers.media.routing import RouteRequest, next_fallback, route
from reckon_sales_agent.storage import schema as s
from reckon_sales_agent.storage.pipeline import (
    DRIVE_STAGES,
    MAX_ATTEMPTS,
    advance,
    fail,
    run_drive_stages,
)
from reckon_sales_agent.storage.schema import (
    PURPOSE_CAROUSELS,
    PURPOSE_IMAGES,
    PURPOSE_VIDEOS,
    JobSnapshot,
)

DEFAULT_CAMPAIGN = "General"
GENERIC_ERROR = "Something went wrong while creating the picture. Please try again."
CHUNK = 64 * 1024
PARENT_ORDER = ("queued", "generating", "quality_check", "needs_review", "uploading", "completed")


@dataclass
class MediaSettings:
    default_monthly_budget: float = bud.DEFAULT_MONTHLY_BUDGET
    allow_fake: bool = False                 # sandbox smoke runs: lets routing pick the fake provider
    min_side: int = 256
    stale_generating_seconds: int = 1800
    stale_queued_seconds: int = 900
    recommended_side: int = 0                # advice only (0 = off); the Frappe build sets 1024: smaller pictures get a "may look soft" warning
    derived_max_bytes: int = 20 * 1024 * 1024


DERIVED_OPS = ("resize", "logo_overlay")
_LOCAL = SimpleNamespace(spec=SimpleNamespace(provider="local", model="pillow"))   # the "provider" of a local edit
REFERENCE_ROLES = ("product", "logo", "reference")


def _iso(epoch: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(epoch))


def _lines(text: str | None) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def aggregate_status(states: set[str]) -> str:
    """A carousel's status from its slides: any failure shows as failed; otherwise the least advanced step."""
    if len(states) == 1:
        return next(iter(states))
    if "failed" in states:
        return "failed"
    if states & {"queued", "generating", "quality_check"}:
        return "generating"
    if "uploading" in states:
        return "uploading"
    if "needs_review" in states:
        return "needs_review"
    return "completed" if "completed" in states else "cancelled"


class _LlmMeter:
    """Counts each AI call in the Company's AI quota and as a non-spending ``llm`` row in Media Generation Usage."""

    def __init__(self, service: MediaStudioService, company: str, job: str):
        self.service, self.company, self.job = service, company, job

    def reserve(self) -> bool:
        gate = self.service.ai_quota
        return True if gate is None else bool(gate(self.company))

    def record(self, skill, model, ok, input_chars, output_chars, latency_ms, note="", call=None) -> None:
        try:
            row = bud.metric_row(self.company, self.job, self.service._period(), "llm", model or "unknown", "llm", 1.0,
                                 "call", f"skill={skill}; ok={ok}; {note}".strip("; "), latency_ms)
            row.input_tokens, row.output_tokens = input_chars // 4, output_chars // 4      # estimate: ~4 characters a token
            if call is not None:                       # the provider's own numbers replace the estimate
                row.input_tokens, row.output_tokens = call.input_tokens, call.output_tokens
                row.actual_cost = float(call.cost_usd or 0.0)      # a Metric row: shown, never counted in the picture budget
                row.provider = call.provider or row.provider
                row.effort, row.cache_read_tokens, row.cache_write_tokens = (call.effort, call.cache_read_tokens,
                                                                             call.cache_write_tokens)
            self.service.budget_store.add(row)
        except Exception as exc:  # noqa: BLE001
            self.service._log_error("Media AI usage not recorded", exc)


class MediaStudioService:
    def __init__(self, repo: MediaRepo, checks: MediaChecks, budget_store: bud.BudgetStore, storage, workspaces,
                 provider_factory: Callable[[ImageModelEntry], Any], skills: SkillRegistry,
                 enqueue: Callable[[str, str], None], *, llm: JsonLLM | None = None,
                 settings: MediaSettings | None = None, now: Callable[[], float] = time.time,
                 log_error: Callable[[str, Exception], None] | None = None,
                 monotonic: Callable[[], float] = time.monotonic,
                 llm_for: Callable[[str], JsonLLM | None] | None = None,
                 ai_quota: Callable[[str], bool] | None = None,
                 runlog_for: Callable[[str, str, str, str], rl.RunRecorder | None] | None = None,
                 notify_finished: Callable[[str, str], None] | None = None,
                 provider_ready: Callable[[ImageModelEntry, str, str], bool] | None = None):
        self.runlog_for, self.notify_finished = runlog_for, notify_finished
        self.monotonic = monotonic
        self.provider_ready = provider_ready
        self.llm_for, self.ai_quota = llm_for, ai_quota
        self.repo, self.checks, self.budget_store = repo, checks, budget_store
        self.storage, self.workspaces, self.provider_factory = storage, workspaces, provider_factory
        self.skills, self._enqueue, self.llm = skills, enqueue, llm
        self.settings, self.now = settings or MediaSettings(), now
        self._log_error = log_error or (lambda title, exc: None)

    # ------------------------------------------------------------------ the AI for the skills

    def _runner(self, company: str, job: str = "") -> SkillRunner:
        """The skill runner for a Company: its AI (None when AI is off or no key is set), counted against the
        Company's AI quota and written to Media Generation Usage as ``llm`` rows."""
        llm = self.llm_for(company) if self.llm_for else self.llm
        return SkillRunner(self.skills, llm, _LlmMeter(self, company, job), self.monotonic)

    # ------------------------------------------------------------------ guards and lookups

    def _recorder(self, job: dict) -> rl.RunRecorder | None:
        """The run log writer for this job (None in tests that do not wire one)."""
        if self.runlog_for is None or not job:
            return None
        return self.runlog_for(job["company"], "Media Generation Job", job["name"], job.get("requested_by") or "")

    def _guard(self, company: str, user: str, action: str) -> None:
        """Company live, subscription active, user allowed in that Company. Fails closed."""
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
        if not job or job["company"] != company:      # same answer for missing and someone else's
            raise PermissionDenied("That job cannot be found.", f"{job_id} not in {company}")
        return job

    def _asset(self, company: str, name: str) -> dict:
        asset = self.repo.get_asset(name) if name else None
        if not asset or asset["company"] != company:
            raise PermissionDenied("That picture cannot be found.", f"{name} not in {company}")
        return asset

    def _brand(self, company: str) -> tuple[BrandRules | None, dict]:
        row = self.repo.brand(company) or {}
        if not row:
            return None, {}
        try:
            rules = BrandRules(colours=_lines(row.get("colours")), tone=row.get("tone") or "",
                               do=_lines(row.get("do_rules")), dont=_lines(row.get("dont_rules")),
                               banned_claims=_lines(row.get("banned_claims")),
                               logo_required=bool(row.get("logo_required")),
                               logo_drive_file_id=row.get("logo_drive_file_id") or "")
        except ValueError:
            rules = None          # a broken brand profile never blocks work; the Brand page tells the person to fix it
        return rules, row

    @staticmethod
    def _campaign(value: str | None) -> str:
        from reckon_sales_agent.storage.service import CAMPAIGN_ID

        campaign = (value or "").strip() or DEFAULT_CAMPAIGN
        if not CAMPAIGN_ID.match(campaign):
            raise ValidationFailed("That campaign name cannot be used for folders.", "campaign id unsafe")
        return campaign

    def _latest_stored(self, asset: str) -> dict | None:
        """Newest revision saved in Drive (references and downloads use this)."""
        for row in sorted(self.repo.revisions(asset), key=lambda r: r["revision"], reverse=True):
            if row.get("drive_file_id"):
                return row
        return None

    def _check_references(self, company: str, names: list[str]) -> list[dict]:
        """Each reference must be this Company's asset with a version saved in the Company's own Drive."""
        out = []
        for name in dict.fromkeys(names):             # de-duplicated, order kept
            asset = self._asset(company, name)
            stored = self._latest_stored(asset["name"])
            if not stored:
                raise ValidationFailed("A reference picture is not saved in Google Drive yet.", f"{name} has no Drive file")
            out.append({"asset": asset["name"], "drive_file_id": stored["drive_file_id"]})
        return out

    def _route(self, company: str, tier: str, language: str, brand: dict, references: bool, max_cost: float | None):
        listed = [p.lower() for p in _lines(brand.get("allowed_providers"))]
        registry = merge_registry(self.repo.registry_rows())
        if self.provider_ready is not None:
            # Only services that can work here (a key is set, the AI is on, the server can draw): a model nobody can call
            # must not be the first choice just because it is listed first.
            ready = [e for e in registry if e.spec.provider == "fake" or self.provider_ready(e, company, language)]
            registry = ready or registry
        return route(registry, RouteRequest(
            company=company, tier=tier, language=language, max_cost_per_image=max_cost, needs_reference=references,
            allowed_providers=frozenset(listed) if listed else None, allow_fake=self.settings.allow_fake,
            allow_cross_retention=bool(brand.get("allow_cross_retention"))))

    def _period(self) -> str:
        return time.strftime("%Y-%m", time.gmtime(self.now()))

    # ------------------------------------------------------------------ create

    def plan_carousel_preview(self, company: str, user: str, request: MediaGenerationRequest,
                              slide_count: int = DEFAULT_SLIDES) -> dict:
        """The slide list and its price, with nothing created or spent. The person reviews it before generating."""
        self._guard(company, user, "view")
        rules, brand = self._brand(company)
        plan = plan_carousel(self.skills, request.brief, request.language, rules, slide_count,
                             runner=self._runner(company))
        decision = self._route(company, request.provider_tier, request.language, brand,
                               bool(request.reference_asset_ids), None)
        per = decision.primary.price_per_image()
        return {"slides": [x.as_dict() for x in plan.slides], "estimated_cost": round(per * len(plan.slides), 6),
                "per_image": per, "written_by_ai": plan.used_llm, "note": plan.note}

    def estimate_cost(self, company: str, user: str, request: MediaGenerationRequest) -> dict:
        """What this request would cost, before anything is made. Spends and reserves nothing; the caller must be
        allowed to create pictures in the Company. Shape (stream S5 reads it by name)::

            {"available": bool, "estimated_cost": float, "currency": "USD",
             "per_item": [{"label": str, "provider": str, "model": str, "unit_cost": float}, ...]}

        ``available`` is False when no image service can take the request (then the cost is 0 and ``reason`` says why
        in plain words). Extra keys: ``within_budget`` and ``remaining_budget`` for the month.
        """
        self._guard(company, user, "create")
        if request.asset_type == "video":
            return {"available": False, "estimated_cost": 0.0, "currency": "USD", "per_item": [],
                    "reason": "Video prices are shown in the Video Studio."}
        references = self._check_references(company, request.reference_asset_ids)
        rules, brand = self._brand(company)
        labels = [""]
        if request.asset_type == "carousel":
            plan = plan_carousel(self.skills, request.brief, request.language, rules, DEFAULT_SLIDES, None)
            labels = [f"Slide {x.number}" for x in plan.slides]
        try:
            decision = self._route(company, request.provider_tier, request.language, brand, bool(references), None)
        except ValidationFailed as exc:
            return {"available": False, "estimated_cost": 0.0, "currency": "USD", "per_item": [],
                    "reason": exc.message_for_user}
        entry = decision.primary
        per = entry.price_per_image()
        items = [{"label": label or "Picture", "provider": entry.spec.provider, "model": entry.spec.model,
                  "unit_cost": per} for label in labels]
        total = round(per * len(items), 6)
        monthly = float(brand.get("monthly_media_budget") or 0) or self.settings.default_monthly_budget
        left = bud.remaining(self.budget_store, company, self._period(), monthly)
        limit = request.budget_limit
        return {"available": True, "estimated_cost": total, "currency": "USD", "per_item": items,
                "remaining_budget": left,
                "within_budget": total <= left + 1e-9 and (limit is None or total <= float(limit) + 1e-9)}

    def list_jobs(self, company: str, user: str, limit: int = 50, status: str | None = None) -> list[dict]:
        """The Company's recent jobs, newest first. A carousel is one entry (its slides are not listed again). Plain
        dicts: ``{job_id, asset_type, status, brief (120 characters), estimated_cost, actual_cost, created_at, asset}``."""
        self._guard(company, user, "view")
        size = max(1, min(int(limit), 200))
        out = []
        for job in self.repo.list_jobs(company, 500):
            if job["company"] != company or job.get("parent_job"):
                continue
            state = self._status(job)
            if status and state != status:
                continue
            kids = self.repo.children(job["name"]) if self._is_parent(job) else []
            actual = sum(float(k.get("actual_cost") or 0) for k in kids) if kids else float(job.get("actual_cost") or 0)
            estimated = float(job.get("estimated_cost") or 0)
            out.append({"job_id": job["name"], "asset_type": job["asset_type"], "status": state,
                        "brief": clean(job.get("brief") or "", 120), "estimated_cost": estimated,
                        "actual_cost": round(actual, 6), "created_at": str(job.get("creation") or ""),
                        "asset": job.get("asset") or None, "usage": self._usage_view(job)})
            if len(out) >= size:
                break
        return out

    @staticmethod
    def _usage_view(job: dict) -> dict:
        """The numbers the job list shows under each job (full detail is in the run log)."""
        return {"models": job.get("ai_models") or "", "input_tokens": int(job.get("ai_input_tokens") or 0),
                "output_tokens": int(job.get("ai_output_tokens") or 0), "cache_tokens": int(job.get("ai_cache_tokens") or 0),
                "ai_cost": float(job.get("ai_cost") or 0), "total_cost": float(job.get("total_run_cost") or 0),
                "seconds": float(job.get("run_seconds") or 0), "retries": int(job.get("retry_count") or 0),
                "price_missing": int(job.get("price_missing_calls") or 0)}

    def create_generation(self, company: str, user: str, request: MediaGenerationRequest) -> MediaJobRef:
        return self._create(company, user, request, source_asset=None, slide_count=DEFAULT_SLIDES)

    def create_carousel(self, company: str, user: str, request: MediaGenerationRequest, slide_count: int) -> MediaJobRef:
        """Same as ``create_generation`` for a carousel, with a chosen slide count."""
        return self._create(company, user, request, source_asset=None, slide_count=slide_count)

    def create_variation(self, company: str, user: str, asset: str, change_request: str,
                         idempotency_key: str | None = None) -> MediaJobRef:
        """A new version of an asset made from its latest saved picture. The old version is never overwritten."""
        self._guard(company, user, "create")
        record = self._asset(company, asset)
        newest = self.repo.get_revision(asset, record["current_revision"])
        base = self._latest_stored(asset)
        if base is None:
            raise ValidationFailed("Only a picture saved in Google Drive can have variations.", "no stored revision")
        if newest and newest["approval_status"] in ("pending_approval", "draft"):
            raise ValidationFailed("Decide on the waiting version first.", "pending revision exists")
        original = (self.repo.get_job(base["generation_job"]) or {}) if base.get("generation_job") else {}
        request = MediaGenerationRequest(
            campaign=record.get("campaign") or None, brief=clean(change_request, 4000) or "variation",
            asset_type="image", language=original.get("language") or "English",
            aspect_ratio=original.get("aspect_ratio") or "1:1", reference_asset_ids=[asset],
            provider_tier=original.get("provider_tier") or "standard", idempotency_key=idempotency_key)
        return self._create(company, user, request, source_asset=asset, slide_count=1,
                            original_brief=original.get("brief") or "")

    def _create(self, company: str, user: str, request: MediaGenerationRequest, *, source_asset: str | None,
                slide_count: int, original_brief: str = "") -> MediaJobRef:
        self._guard(company, user, "create")
        campaign = self._campaign(request.campaign)
        with self.budget_store.lock(company):          # one creator per Company at a time: key lookup, reserve, create
            if request.idempotency_key:
                existing = self.repo.find_job_by_key(company, request.idempotency_key)
                if existing:
                    return self._ref(self._job(company, existing))
            references = self._check_references(company, request.reference_asset_ids)
            rules, brand = self._brand(company)
            carousel = request.asset_type == "carousel"
            plan: CarouselPlan | None = None
            held = rl.RunRecorder(rl.BufferStore(), company, "", "")     # the plan is made before the job exists
            if carousel:
                with rl.run_scope(held):
                    plan = plan_carousel(self.skills, request.brief, request.language, rules, slide_count,
                                         runner=self._runner(company))
            count = len(plan.slides) if plan else 1
            limit_each = (request.budget_limit / count) if request.budget_limit is not None else None
            decision = self._route(company, request.provider_tier, request.language, brand, bool(references), limit_each)
            per = decision.primary.price_per_image()
            estimate = round(per * count, 6)
            if request.budget_limit is not None and estimate > float(request.budget_limit) + 1e-9:
                raise BudgetExceeded("The estimated cost is above the spending limit you set.", "request limit")
            monthly = float(brand.get("monthly_media_budget") or 0) or self.settings.default_monthly_budget
            trace = request.trace_id or uuid.uuid4().hex     # keep the execution's trace id when there is one
            common = {"company": company, "requested_by": user, "campaign": campaign if request.campaign else "",
                      "language": request.language, "aspect_ratio": request.aspect_ratio,
                      "provider_tier": request.provider_tier, "budget_limit": request.budget_limit or 0,
                      "reference_assets": "\n".join(r["asset"] for r in references), "status": "queued",
                      "trace_id": trace, "provider": decision.primary.spec.provider, "model": decision.primary.spec.model}
            parent = None
            created: list[tuple[str, str]] = []
            try:
                if carousel:
                    parent = self.repo.create_job({**common, "asset_type": "carousel", "brief": request.brief,
                                                   "estimated_cost": estimate,
                                                   "idempotency_key": request.idempotency_key or "",
                                                   "plan": json.dumps([x.as_dict() for x in plan.slides]),
                                                   "skill_pins": plan.skill_pin})
                    plan_note = {"request_details": json.dumps({"llm_note": plan.note})} if plan.note else {}
                    anchor = (f"Slide {{n}} of {len(plan.slides)} of one carousel. Use exactly the same colours, fonts, "
                              "layout style and logo placement on every slide. ")
                    briefs = [(x.number, anchor.format(n=x.number) + f"{x.title}. {x.body} {x.image_brief}".strip())
                              for x in plan.slides]
                else:
                    briefs = [(0, request.brief)]
                for number, brief in briefs:
                    fields = {**common, "asset_type": request.asset_type, "brief": clean(brief, 4000),
                              "estimated_cost": per, "slide_no": number, "parent_job": parent or "",
                              "source_asset": source_asset or "", **(plan_note if carousel else {}),
                              "idempotency_key": "" if parent else (request.idempotency_key or "")}
                    if source_asset:
                        fields["plan"] = json.dumps({"original_brief": clean(original_brief, 1500)})
                    name = self.repo.create_job(fields)
                    created.append((name, ""))
                    usage = bud.reserve(self.budget_store, company, name, self._period(), decision.primary.spec.provider,
                                        decision.primary.spec.model, per, monthly)
                    self.repo.update_job(name, usage=usage)
                    created[-1] = (name, usage)
            except Exception:
                for name, usage in created:              # nothing is left reserved by a refused request
                    if usage:
                        bud.release(self.budget_store, usage)
                    self.repo.update_job(name, status="cancelled", error_code="not_created")
                if parent:
                    self.repo.update_job(parent, status="cancelled", error_code="not_created")
                raise
            for kept in (held.store.steps(company, "", "") if parent else []):      # the plan's steps now belong to the job
                recorder = self._recorder({"company": company, "name": parent, "requested_by": user})
                if recorder:
                    recorder.add(kept)
            if parent:
                rec = self._recorder({"company": company, "name": parent, "requested_by": user})
                if rec:
                    rec.add(rl.Step(rl.KIND_NOTICE, "Carousel requested", f"{count} slides planned for: {rl.excerpt(request.brief)}",
                                    rl.INFO))
            for name, _usage in created:
                self._enqueue(name, "generate")
            return MediaJobRef(job_id=parent or created[0][0], status="queued", estimated_cost=estimate,
                               approval_required=True, trace_id=trace)

    def _ref(self, job: dict) -> MediaJobRef:
        return MediaJobRef(job_id=job["name"], status=self._status(job),
                           estimated_cost=float(job.get("estimated_cost") or 0), approval_required=True,
                           trace_id=job.get("trace_id") or "")

    # ------------------------------------------------------------------ read

    def _is_parent(self, job: dict) -> bool:
        return job["asset_type"] == "carousel" and not job.get("parent_job")

    def _status(self, job: dict) -> str:
        if not self._is_parent(job):
            return job["status"]
        kids = self.repo.children(job["name"])
        return aggregate_status({k["status"] for k in kids}) if kids else job["status"]

    def get_job(self, company: str, user: str, job_id: str) -> dict:
        self._guard(company, user, "view")
        job = self._job(company, job_id)
        kids = self.repo.children(job_id) if self._is_parent(job) else []
        notes = [n for n in (job.get("quality_notes") or "").splitlines() if n]
        view = {
            "job_id": job["name"], "status": self._status(job), "asset_type": job["asset_type"],
            "estimated_cost": float(job.get("estimated_cost") or 0), "actual_cost": float(job.get("actual_cost") or 0),
            "asset": job.get("asset") or None, "revision": job.get("revision") or None,
            "quality_status": job.get("quality_status"), "quality_notes": notes, "trace_id": job.get("trace_id"),
            "error_code": job.get("error_code") or None, "error": job.get("error_message") or None,
            "fallbacks": json.loads(job["fallback_log"]) if job.get("fallback_log") else [],
            "can_retry_upload": self._can_retry_upload(job), "campaign": job.get("campaign") or None,
            "usage": self._usage_view(job),
        }
        if kids:
            view["actual_cost"] = round(sum(float(k.get("actual_cost") or 0) for k in kids), 6)
            view["slides"] = [{"slide": k.get("slide_no"), "job_id": k["name"], "status": k["status"],
                               "asset": k.get("asset") or None} for k in sorted(kids, key=lambda k: k.get("slide_no") or 0)]
            view["plan"] = json.loads(job["plan"]) if job.get("plan") else []
        return view

    def _can_retry_upload(self, job: dict) -> bool:
        if job["status"] != "failed" or not job.get("processing_job"):
            return False
        snap = self.repo.processing_store().load(job["processing_job"])
        return bool(snap and snap.status == s.FAILED and snap.failed_at_state in DRIVE_STAGES
                    and snap.attempts < MAX_ATTEMPTS)

    def _view(self, asset: dict) -> MediaAssetView:
        revision = self.repo.get_revision(asset["name"], asset["current_revision"]) or {}
        stored = self._latest_stored(asset["name"]) or {}
        notes = [n for n in (revision.get("quality_notes") or "").splitlines() if n]
        return MediaAssetView(
            name=asset["name"], asset_type=asset["asset_type"], campaign=asset.get("campaign") or None,
            filename=asset.get("filename") or "", mime_type=asset.get("mime_type") or revision.get("mime_type") or "",
            drive_file_id=stored.get("drive_file_id") or "", revision=int(asset["current_revision"]),
            approval_status=revision.get("approval_status") or asset["approval_status"], quality_notes=notes,
            created_by=asset.get("created_by_user") or "", created_at=str(asset.get("creation") or ""),
            extra={"quality_status": revision.get("quality_status"), "stored_revision": stored.get("revision"),
                   "slide": asset.get("slide_no") or None, "group": asset.get("group_job") or None,
                   "origin": asset.get("origin") or "generated", "source_asset": asset.get("source_asset") or None,
                   "variant_label": asset.get("variant_label") or "", "reference_role": asset.get("reference_role") or None,
                   "human_review_required": bool(revision.get("human_review_required") or asset.get("human_review_required")),
                   "review_reasons": [r for r in (revision.get("review_reasons") or "").splitlines() if r],
                   "change_description": revision.get("change_description") or "",
                   "provider": asset.get("provider") or revision.get("provider") or "",
                   "model": asset.get("model") or revision.get("model") or "",
                   "approved_by": revision.get("approved_by"),
                   "approved_on": str(revision.get("approved_on") or "") or None})

    def list_assets(self, company: str, user: str, campaign: str | None = None, approval_status: str | None = None,
                    limit: int = 50) -> list[MediaAssetView]:
        self._guard(company, user, "view")
        rows = self.repo.list_assets(company, campaign, approval_status, max(1, min(int(limit), 200)))
        return [self._view(r) for r in rows if r["company"] == company]

    def draft_available(self, company: str, asset: str, revision: int | None = None) -> bool:
        """True when the version can still be shown: saved to Drive, or its draft file is still in the workspace.

        The Approval Inbox uses it so an expired draft is not offered for approval (the preview would fail)."""
        record = self._asset(company, asset)
        row = self.repo.get_revision(asset, revision or record["current_revision"])
        if row is None or row["company"] != company:
            return False
        if row.get("drive_file_id"):
            return True
        job = self.repo.get_job(row.get("generation_job") or "")
        snap = self.repo.processing_store().load(job["processing_job"]) if job and job.get("processing_job") else None
        if not snap or snap.company != company or not snap.temp_file:
            return False
        return self.workspaces.file_path(snap.name, snap.temp_file).is_file()

    def get_asset(self, company: str, user: str, asset: str) -> MediaAssetView:
        self._guard(company, user, "view")
        return self._view(self._asset(company, asset))

    def open_asset(self, company: str, user: str, asset: str, revision: int | None = None) -> Iterator[bytes]:
        """Bytes of a version: from Drive when saved there; otherwise the waiting draft from the temporary workspace."""
        self._guard(company, user, "view")
        record = self._asset(company, asset)
        row = self.repo.get_revision(asset, revision or record["current_revision"])
        if row is None or row["company"] != company:
            raise PermissionDenied("That picture cannot be found.", "revision missing")
        if row.get("drive_file_id"):
            ref = self.storage.get_reference(company, row["drive_file_id"])  # tenant check now, before streaming starts
            return SizedStream(self.storage.open_stream(company, row["drive_file_id"]), getattr(ref, "size", None))
        job = self.repo.get_job(row.get("generation_job") or "")
        snap = self.repo.processing_store().load(job["processing_job"]) if job and job.get("processing_job") else None
        if not snap or snap.company != company or not snap.temp_file:
            raise ValidationFailed("This draft is no longer available. Please create it again.", "no temp file")
        path = self.workspaces.file_path(snap.name, snap.temp_file)
        if not path.is_file():
            raise ValidationFailed("This draft expired. Please create it again.", "temp file gone")
        return SizedStream(_file_chunks(path), path.stat().st_size)

    # ------------------------------------------------------------------ cancel

    def cancel_job(self, company: str, user: str, job_id: str) -> MediaJobRef:
        self._guard(company, user, "create")
        job = self._job(company, job_id)
        if self._is_parent(job):
            for kid in self.repo.children(job_id):
                self._cancel_one(kid)
            if all(k["status"] in ("cancelled", "completed") for k in
                   (self.repo.get_job(c["name"]) for c in self.repo.children(job_id))):
                self._walk_parent(job_id, "cancelled")
        else:
            self._cancel_one(job)
        self.repo.commit()
        return self._ref(self._job(company, job_id))

    def _cancel_one(self, job: dict) -> None:
        status = job["status"]
        if status in ("completed", "cancelled", "uploading", "failed"):
            return                                   # finished, or Drive is being written: cannot be undone here
        if status in ("generating", "quality_check"):
            self.repo.update_job(job["name"], cancel_requested=1)    # the worker stops at its next check
            return
        if job.get("usage"):
            bud.release(self.budget_store, job["usage"])
        if status == "needs_review":
            self._discard_draft(job, "cancelled")
        self.repo.update_job(job["name"], status="cancelled", cancel_requested=1, error_code="cancelled")

    def _discard_draft(self, job: dict, reason: str) -> None:
        """Reject the waiting revision and delete the temporary file. Nothing was ever stored outside the workspace."""
        if job.get("asset") and job.get("revision"):
            row = self.repo.get_revision(job["asset"], job["revision"])
            if row and row["approval_status"] in ("draft", "pending_approval"):
                self.repo.update_revision(job["asset"], job["revision"], approval_status="rejected")
                record = self.repo.get_asset(job["asset"])
                if record and record["approval_status"] in ("draft", "pending_approval"):
                    self.repo.update_asset(job["asset"], approval_status="rejected")
        proc = job.get("processing_job")
        if proc:
            store = self.repo.processing_store()
            snap = store.load(proc)
            if snap and snap.status not in (s.COMPLETED, s.FAILED):
                fail(store, snap, SalesAgentError("Discarded.", reason, code=reason))
            self.workspaces.release(proc)

    # ------------------------------------------------------------------ worker: generate

    def run_generation(self, job_id: str) -> str:
        """RQ worker. Idempotent: a duplicate or late run of a job that is not queued does nothing.

        Everything the job uses is written to its run log, and when it finishes (ready, failed or blocked) the person
        who asked is told: ``notify_finished`` queues the alert, whose worker checks the Company and permission again."""
        job = self.repo.get_job(job_id)
        if not job:
            return "missing"
        if job["status"] != "queued":
            return "skipped"
        recorder = self._recorder(job)
        with rl.run_scope(recorder):
            rl.note(rl.KIND_NOTICE, "Started", self._started_text(job), rl.INFO)
            result = self._run_generation(job_id)
            self._close_log(job_id, result, recorder)
        self._announce(job_id, result)
        return result

    @staticmethod
    def _started_text(job: dict) -> str:
        kind = {"carousel": "a carousel slide", "image": "a picture"}.get(job.get("asset_type") or "image", "a picture")
        slide = f" (slide {job['slide_no']})" if job.get("slide_no") else ""
        return (f"Asked for {kind}{slide}, shape {job.get('aspect_ratio') or '1:1'}, language {job.get('language') or 'English'}. "
                f"Your words: {rl.excerpt(job.get('brief') or '')}")

    def _close_log(self, job_id: str, result: str, recorder: rl.RunRecorder | None) -> None:
        fresh = self.repo.get_job(job_id) or {}
        if result == "failed":
            outcome = runalert.outcome_for(fresh.get("status") or "failed", fresh.get("error_message") or "", fresh.get("error_code") or "")
            rl.note(rl.KIND_NOTICE, "Stopped: it did not work" if outcome == runalert.FAILED else "Stopped: blocked",
                    fresh.get("error_message") or "Something went wrong.", rl.FAILED if outcome == runalert.FAILED else rl.BLOCKED)
        elif result == "cancelled":
            rl.note(rl.KIND_NOTICE, "Stopped by you", "The job was cancelled before it finished.", rl.INFO)
        elif result == "needs_review":
            rl.note(rl.KIND_NOTICE, "Ready for your review", "The picture waits for your approval before it is saved to Google Drive.", rl.DONE)
        if recorder:
            recorder.refresh()
            self.repo.commit()

    def _announce(self, job_id: str, result: str) -> None:
        """Queue the 'it is finished' alert: one per picture, one per carousel (when its last slide ends)."""
        if self.notify_finished is None or result not in ("needs_review", "failed"):
            return
        try:
            job = self.repo.get_job(job_id) or {}
            target = job_id
            if job.get("parent_job"):
                kids = self.repo.children(job["parent_job"])
                if any(k["status"] in ("queued", "generating", "quality_check") for k in kids):
                    return
                target = job["parent_job"]
            self.notify_finished("Media Generation Job", target)
        except Exception as exc:  # noqa: BLE001 - an alert problem never fails the job
            self._log_error("Media alert not queued", exc)

    def _run_generation(self, job_id: str) -> str:
        job = self.repo.get_job(job_id)
        company, user = job["company"], job["requested_by"]
        if job.get("operation") in DERIVED_OPS:
            return self._run_derived(job)
        try:
            self._guard(company, user, "create")
            usage = self.budget_store.get(job.get("usage") or "")
            if usage is None or usage.company != company or usage.status != bud.RESERVED:
                raise BudgetExceeded("The picture budget for this job is no longer reserved.", "no reservation")
        except SalesAgentError as exc:
            self._stop(job, exc, release=True)
            return "failed"
        if job.get("cancel_requested"):
            self._stop(job, SalesAgentError("Cancelled.", code="cancelled"), release=True, status="cancelled")
            return "cancelled"
        self.repo.update_job(job_id, status="generating")
        self.repo.commit()
        try:
            self._generate(job)
        except SalesAgentError as exc:
            self._stop(job, exc, release=not self._billed(job_id),
                       status="cancelled" if exc.code == "cancelled" else "failed")
            return "cancelled" if exc.code == "cancelled" else "failed"
        except Exception as exc:  # noqa: BLE001
            self._log_error(f"Media job {job_id} failed", exc)
            self._stop(job, SalesAgentError(GENERIC_ERROR, type(exc).__name__, code="error"),
                       release=not self._billed(job_id))
            return "failed"
        self._refresh_parent(job)
        return "needs_review"

    def _svg_designer(self, company: str, job_id: str, job: dict, rules: BrandRules | None, brand: dict):
        """The function the Claude-drawn provider calls: runs the ``svg-designer`` skill through the Company's AI (quota,
        model, pause on a billing problem and usage rows all apply) and returns the SVG text. The brief is quoted data."""
        runner = self._runner(company, job_id)
        colours = ", ".join(rules.colours) if rules and rules.colours else "a calm blue palette with white"

        def design(prompt: str, aspect_ratio: str, width: int, height: int) -> str:
            values = {"brief": clean(job["brief"]), "brand_summary": brand_summary(rules), "language": job["language"],
                      "aspect_ratio": aspect_ratio, "width": str(width), "height": str(height), "colours": colours}
            run = runner.run("svg-designer", values, frozenset({"brief", "brand_summary"}), SvgOut, job["language"], 14000)
            if run.data is None:
                raise ProviderUnavailable(run.note or "The AI could not draw this picture. Try again.", "svg designer")
            self.repo.update_job(job_id, skill_pins="\n".join(p for p in ((self.repo.get_job(job_id) or {}).get("skill_pins"),
                                                                          run.skill_pin) if p))
            return run.data.svg

        return design

    def _billed(self, job_id: str) -> bool:
        job = self.repo.get_job(job_id) or {}
        row = self.budget_store.get(job.get("usage") or "")
        return bool(row and row.status == bud.RECONCILED)

    def _required_logo(self, company: str, brand: dict) -> bytes | None:
        """The logo to put on every picture, when the brand rules require it and one is set. Read before any money is
        spent: if it cannot be read, the job fails instead of making a picture without it."""
        if not (brand.get("logo_required") and brand.get("logo_drive_file_id")):
            return None
        file_id = brand["logo_drive_file_id"]
        self.storage.get_reference(company, file_id)                        # tenant check on the Drive file
        logo = self._read_stored(company, file_id, brand_logo.MAX_LOGO_BYTES)
        imaging._open(logo)
        return logo

    def _generate(self, job: dict) -> None:
        job_id, company = job["name"], job["company"]
        rules, brand = self._brand(company)
        reserved = self.budget_store.get(job["usage"])
        reference_bytes = self._read_references(company, _lines(job.get("reference_assets")))
        logo = self._required_logo(company, brand)
        position = brand.get("logo_position") or imaging.DEFAULT_LOGO_POSITION
        proc = self.repo.create_processing_job(company, f"media:{job_id}")
        self.repo.update_job(job_id, processing_job=proc)
        store = self.repo.processing_store()
        advance(store, store.load(proc), s.GENERATING)
        # prompt (skill) --------------------------------------------------------------------------------------
        # Decide the picture service first: the Claude-drawn one writes its own drawing brief.
        decision = self._route(company, job["provider_tier"], job["language"], brand, bool(reference_bytes),
                               reserved.estimated_cost)
        listed = [p.lower() for p in _lines(brand.get("allowed_providers"))]
        if decision.primary.spec.provider == "fake" and fake_only_warning(listed):
            rl.note(rl.KIND_NOTICE, "Only the test picture maker is allowed", fake_only_warning(listed), rl.INFO)
        llm_note = ""
        if job.get("source_asset"):
            rl.note(rl.KIND_REVISION, "Changing an existing picture", f"Change asked for: {rl.excerpt(job.get('brief') or '')}", rl.INFO)
            variation = self.skills.get("image-variation")
            original = json.loads(job["plan"]).get("original_brief", "") if job.get("plan") else ""
            prompt, pins = clean(f"{original} Change: {job['brief']}", 3500), variation.pin
        elif is_claude_drawn(decision.primary):
            # The drawing skill is itself the prompt writer: asking the AI for a picture description first costs two
            # extra paid calls and the answer is never used (live test, 22 Dec 2026).
            prompt, pins = deterministic_prompt(job["brief"], rules, job["aspect_ratio"], job["language"],
                                                len(reference_bytes)), ""
            rl.note(rl.KIND_NOTICE, rl.SKILL_TITLES["image-prompt-engineer"],
                    "Skipped: the AI that draws this graphic writes its own drawing plan from your brief.", rl.INFO)
        else:
            engineered = engineer_prompt(self.skills, job["brief"], rules, job["language"], job["aspect_ratio"],
                                         len(reference_bytes), runner=self._runner(company, job_id))
            prompt, pins = engineered.prompt, engineered.skill_pin
            llm_note = engineered.note or json.loads(job.get("request_details") or "{}").get("llm_note", "")
        if logo is not None:                       # the model must not invent one where the real one will go
            keep_clear = (f" Do not draw any logo. Keep the {position.replace('_', ' ')} area plain: the real logo is "
                          "added there afterwards.")
            prompt += keep_clear
            job = {**job, "brief": job["brief"] + keep_clear}
        pins = "\n".join(p for p in (job.get("skill_pins"), pins) if p)
        self.repo.update_job(job_id, skill_pins=pins)
        if (self.repo.get_job(job_id) or {}).get("cancel_requested"):
            raise SalesAgentError("Cancelled.", code="cancelled")
        # provider with explicit, logged fallback ----------------------------------------------------------------
        entry, tried, log = decision.primary, [], []
        while True:
            provider = self.provider_factory(entry)
            bind = getattr(provider, "bind_designer", None)
            if bind is not None:                       # Claude-drawn graphics: the Company's own AI draws the SVG
                bind(self._svg_designer(company, job_id, job, rules, brand))
            started = self.monotonic()
            self._metric(company, job_id, entry, "provider_call")
            try:
                result = provider.generate(prompt, job["aspect_ratio"], reference_bytes)
                latency = int((self.monotonic() - started) * 1000)
                self._metric(company, job_id, entry, "latency", unit="ms", latency_ms=latency)
                break
            except (ProviderUnavailable, Timeout, ProviderRejected) as exc:
                self._metric(company, job_id, entry, "provider_error", unit=classify_provider_error(exc),
                             meta=exc.code)
                rl.note(rl.KIND_IMAGE, "The picture service did not work", exc.message_for_user, rl.FAILED,
                        provider=entry.spec.provider, model=entry.spec.model, cost_usd=0.0,
                        duration_ms=int((self.monotonic() - started) * 1000))
                if isinstance(exc, ProviderRejected) and exc.code != "provider_auth":
                    raise                              # a policy refusal would be refused elsewhere too
                tried.append(entry.key)
                step = next_fallback(decision, tried, exc.code)
                if step is None:
                    self.repo.update_job(job_id, fallback_log=json.dumps(log))
                    raise
                entry, record = step
                rl.note(rl.KIND_RETRY, "Trying another picture service",
                        f"Switched from {record.from_model} to {record.to_model}.", rl.INFO,
                        provider=entry.spec.provider, model=entry.spec.model)
                log.append(record.as_log())
                self._metric(company, job_id, entry, "fallback", meta=f"{record.from_model}->{record.to_model}")
        self.repo.update_job(job_id, fallback_count=len(log), latency_ms=latency)
        if log:
            self.repo.update_job(job_id, fallback_log=json.dumps(log))
        self.repo.update_job(job_id, status="quality_check")
        # checks, cost, temporary file ----------------------------------------------------------------------------
        is_fake = entry.spec.provider == "fake"
        known = set() if is_fake else self.repo.known_hashes(company)
        phashes = set() if is_fake else self._known_phashes(company)
        picture, stamped = result.data, False
        if logo is not None:
            try:
                facts_of(picture)
            except ValidationFailed:
                pass                                              # not a picture: the check below says so
            else:
                picture, _mime = imaging.overlay_logo(
                    picture, logo, position, float(brand.get("logo_scale_pct") or imaging.DEFAULT_LOGO_SCALE),
                    float(brand.get("logo_margin_pct") if brand.get("logo_margin_pct") is not None
                          else imaging.DEFAULT_LOGO_MARGIN))
                stamped = True
                rl.note(rl.KIND_NOTICE, "Added your logo",
                        f"Your logo file was placed {position.replace('_', ' ')} on the picture.", rl.DONE)
        facts, report = check_image(
            picture, job["aspect_ratio"], known, rules.colours if rules else [],
            bool(rules and rules.logo_required) and not stamped, 16 if is_fake else self.settings.min_side,
            logo_stamped=stamped, colour_data=result.data,
            brief=job.get("brief") or "", known_phashes=phashes,
            recommended_side=0 if is_fake else self.settings.recommended_side,
            product_references=len(reference_bytes) if job.get("reference_assets") else 0)
        if facts is None:
            raise ProviderRejected("The image service did not return a usable picture. Please try again.",
                                   "unusable output")
        report.checks.append(Check("ai_vision", INFO, VISION_NOTE))
        # A Claude-drawn graphic has no image price: its cost is the AI call(s), already counted from the real tokens.
        price = 0.0 if is_claude_drawn(entry) else entry.price_per_image()
        pins = (self.repo.get_job(job_id) or {}).get("skill_pins") or pins
        rl.note(rl.KIND_IMAGE, "Drew the picture",
                f"Asked {entry.spec.provider} ({entry.spec.model}) for a {job['aspect_ratio']} picture. "
                f"It returned a {facts.width}x{facts.height} picture.", rl.DONE, provider=entry.spec.provider,
                model=entry.spec.model, input_tokens=result.usage.input_tokens, output_tokens=result.usage.output_tokens,
                cost_usd=price, duration_ms=latency)
        bud.reconcile(self.budget_store, job["usage"], price, entry.spec.provider, entry.spec.model,
                      resolution=f"{facts.width}x{facts.height}", input_tokens=result.usage.input_tokens,
                      output_tokens=result.usage.output_tokens, latency_ms=latency,
                      response_meta=f"images={result.usage.images}; mime={facts.mime}")
        self.repo.update_job(job_id, actual_cost=price, provider=entry.spec.provider, model=entry.spec.model)
        revision = self.repo.next_revision(job["source_asset"]) if job.get("source_asset") else 1
        filename = f"media-{job_id}-r{revision}.{EXTENSIONS[facts.mime]}"
        self.workspaces.write(proc, filename, [picture])
        self.repo.set_processing_fields(proc, temp_file=filename, mime_type=facts.mime, expected_sha256=facts.sha256)
        snap = store.load(proc)
        advance(store, snap, s.TEMPORARY_OUTPUT)
        advance(store, snap, s.QUALITY_CHECK)
        status = "failed" if not report.passed else "needs_attention" if report.notes() else "passed"
        notes = "\n".join(report.notes())
        rl.note(rl.KIND_CHECK, "Quality checks",
                "All checks passed." if status == "passed" else notes or "The checks found a problem.",
                rl.DONE if status == "passed" else rl.FAILED if status == "failed" else rl.INFO)
        approval = "draft" if status == "failed" else "pending_approval"
        change = ("Generated from the brief. " + llm_note + " " + " ".join(report.info()[-1:])).strip() \
            if not job.get("source_asset") else ""
        asset = self._record_revision(job, revision, facts, filename, status, notes, approval, entry, pins, report,
                                      change=change)
        self.repo.update_job(job_id, status="needs_review", asset=asset, revision=revision, quality_status=status,
                             quality_notes=notes, workspace_ref=proc, drive_upload_status="Pending")
        self.repo.commit()

    def _record_revision(self, job, revision, facts, filename, status, notes, approval, entry, pins, report=None,
                         origin: str = "generated", change: str = "", extra: dict | None = None) -> str:
        review = bool(report and report.human_review_required)
        reasons = "\n".join(report.review_reasons) if report else ""
        prompt_version = pins.splitlines()[-1] if pins else ""
        extra = extra or {}
        if job.get("source_asset") and origin == "generated":
            asset = job["source_asset"]
            self.repo.update_asset(asset, current_revision=revision, human_review_required=1 if review else 0)
        else:
            asset = self.repo.create_asset({
                "company": job["company"], "asset_type": job["asset_type"], "campaign": job.get("campaign") or "",
                "filename": filename, "mime_type": facts.mime, "drive_file_id": "", "checksum_sha256": facts.sha256,
                "current_revision": revision, "approval_status": approval, "created_by_user": job["requested_by"],
                "group_job": job.get("parent_job") or "", "slide_no": job.get("slide_no") or 0,
                "provider": entry.spec.provider, "model": entry.spec.model, "prompt_version": prompt_version,
                "generation_job": job["name"], "file_size": facts.size, "origin": origin,
                "source_asset": job.get("source_asset") if origin == "derived" else "",
                "variant_label": extra.get("variant_label", ""), "human_review_required": 1 if review else 0})
        self.repo.create_revision({
            "company": job["company"], "asset": asset, "revision": revision, "approval_status": approval,
            "checksum_sha256": facts.sha256, "mime_type": facts.mime, "size_bytes": facts.size, "width": facts.width,
            "height": facts.height, "quality_status": status, "quality_notes": notes, "generation_job": job["name"],
            "provider": entry.spec.provider, "model": entry.spec.model, "skill_pins": pins,
            "created_by_user": job["requested_by"], "perceptual_hash": report.phash if report else "",
            "human_review_required": 1 if review else 0, "review_reasons": reasons,
            "change_description": change or (clean(job.get("brief") or "", 300) if job.get("source_asset") else "Generated from the brief."),
            "operation": job.get("operation") or "generate", "preset": extra.get("preset", ""),
            "source_revision": extra.get("source_revision") or 0})
        return asset

    def _metric(self, company: str, job: str, entry, category: str, unit: str = "count", latency_ms: int = 0,
                meta: str = "") -> None:
        """Provider calls, latency, fallbacks and errors as non-spending usage rows (feeds ``media.metrics``). A failure
        to record one must never fail the picture."""
        try:
            self.budget_store.add(bud.metric_row(company, job, self._period(), entry.spec.provider, entry.spec.model,
                                                 category, 1.0, unit, meta, latency_ms))
        except Exception as exc:  # noqa: BLE001
            self._log_error(f"Media metric {category} not recorded", exc)

    # ------------------------------------------------------------------ skills that need no picture job

    def analyze_brand_notes(self, company: str, user: str, notes: str, language: str = "English") -> dict:
        """Brand rules suggested from notes the person pasted (skill ``brand-analyzer``). Nothing is saved: the person
        reads the suggestion and saves it on the Brand page. ``note`` says when the standard rules were used instead."""
        self._guard(company, user, "view")
        text = clean(notes, 4000)
        run = self._runner(company).run("brand-analyzer", {"brand_notes": text, "language": language},
                                        frozenset({"brand_notes"}), BrandOut, language, 1200)
        data = run.data or deterministic_brand(text)
        return {"rules": data.model_dump(), "written_by_ai": run.used_llm, "note": run.note, "skill": run.skill_pin}

    def check_brand_compliance(self, company: str, user: str, asset: str, caption: str = "") -> dict:
        """Brand check of a picture's facts and its caption (skill ``brand-compliance-checker``). Banned claims in
        the caption are always found by rule, whatever the model says; the model may only add findings. It reads
        measured facts, never the picture itself."""
        self._guard(company, user, "view")
        record = self._asset(company, asset)
        rules, _brand = self._brand(company)
        stored = self._latest_stored(asset) or {}
        facts = (f"{stored.get('width', '?')}x{stored.get('height', '?')} {record.get('mime_type', '')}, "
                 f"quality: {stored.get('quality_status', 'not run')}")
        caption = clean(caption, 2000)
        found = banned_claims_in(caption, rules)
        findings = [f"The caption uses a claim your brand rules ban: {x}." for x in found]
        run = self._runner(company).run(
            "brand-compliance-checker", {"brand_summary": brand_summary(rules), "image_facts": facts, "caption": caption},
            frozenset({"brand_summary", "image_facts", "caption"}), ComplianceOut, "English", 800)
        compliant = not found
        if run.data is not None:
            findings += [x for x in run.data.findings if x not in findings]
            compliant = compliant and run.data.compliant
        return {"compliant": compliant and not findings, "findings": findings, "written_by_ai": run.used_llm,
                "note": run.note, "vision": VISION_NOTE}

    def plan_resize(self, company: str, user: str, asset: str, targets: list[str]) -> dict:
        """How each platform size should be made (skill ``social-resizer``): crop or pad. A crop that would lose over
        30% of the picture is always changed to padding. Nothing is created."""
        self._guard(company, user, "view")
        self._asset(company, asset)
        stored = self._latest_stored(asset)
        if not stored or not stored.get("width") or not stored.get("height"):
            raise ValidationFailed("Only a picture saved in Google Drive can be resized.", "no stored revision")
        sizes = imaging.expand_targets(targets)
        by_key = {x.key: x for x in sizes}

        def loss(source, key):
            return imaging.crop_loss(source[0], source[1], by_key[key].width / by_key[key].height)

        plans, run = plan_resizes(self._runner(company), (int(stored["width"]), int(stored["height"])),
                                  [x.key for x in sizes], loss)
        return {"plans": [p.model_dump() for p in plans.plans], "written_by_ai": run.used_llm, "note": run.note}

    def _known_phashes(self, company: str) -> set[str]:
        source = getattr(self.repo, "known_phashes", None)
        return set(source(company)) if source else set()

    def _read_references(self, company: str, names: list[str]) -> list[bytes]:
        blobs = []
        for name in names:
            asset = self._asset(company, name)               # re-checked in the worker
            stored = self._latest_stored(asset["name"])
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

    def _stop(self, job: dict, exc: SalesAgentError, *, release: bool, status: str = "failed") -> None:
        """End a job without a usable result: say why in plain words, free the reservation, drop an empty workspace."""
        fresh = self.repo.get_job(job["name"]) or job
        if release and fresh.get("usage"):
            bud.release(self.budget_store, fresh["usage"])
        if fresh["status"] not in ("completed", "cancelled"):
            self.repo.update_job(job["name"], status=status, error_code=exc.code,
                                 error_message=exc.message_for_user[:500])
        proc = fresh.get("processing_job")
        if proc and not fresh.get("asset"):               # nothing was produced: no file to keep
            try:
                store = self.repo.processing_store()
                snap = store.load(proc)
                if snap and snap.status not in (s.COMPLETED, s.FAILED):
                    fail(store, snap, exc)
                self.workspaces.release(proc)
            except Exception as inner:  # noqa: BLE001
                self._log_error(f"Media job {job['name']} cleanup failed", inner)
        self.repo.commit()
        self._refresh_parent(fresh)

    def _walk_parent(self, parent: str, target: str) -> None:
        """Move a carousel's own job forward along its state machine (or straight to failed/cancelled)."""
        row = self.repo.get_job(parent)
        if not row or row["status"] == target:
            return
        if target in ("failed", "cancelled"):
            self.repo.update_job(parent, status=target)
        elif row["status"] in PARENT_ORDER and target in PARENT_ORDER:
            for step in PARENT_ORDER[PARENT_ORDER.index(row["status"]) + 1:PARENT_ORDER.index(target) + 1]:
                self.repo.update_job(parent, status=step)

    def _refresh_parent(self, job: dict) -> None:
        parent = job.get("parent_job")
        if parent:
            kids = self.repo.children(parent)
            if kids:
                self._walk_parent(parent, aggregate_status({k["status"] for k in kids}))
            self.repo.commit()

    # ------------------------------------------------------------------ approval and upload

    def decide_approval(self, company: str, user: str, asset: str, revision: int,
                        decision: Literal["approve", "reject"], comment: str = "") -> MediaAssetView:
        """Record who decided which version and when; an approval saves the picture to Drive."""
        self._guard(company, user, "approve")
        self._asset(company, asset)
        row = self.repo.get_revision(asset, int(revision))
        if row is None or row["company"] != company:
            raise PermissionDenied("That picture cannot be found.", "revision missing")
        check_can_decide(row, decision)
        if not row.get("generation_job") and row.get("drive_file_id"):
            return self._decide_stored(company, user, asset, row, decision, comment)   # Canva version: already in Drive
        job = self._job(company, row["generation_job"])
        if decision == "approve":
            self._prepare_upload(company, job)             # Drive connected, draft still there: before any record
        self.repo.add_approval({"company": company, "asset": asset, "revision": int(revision), "decision": decision,
                                "decided_by": user, "decided_on": _iso(self.now()), "comment": clean(comment, 500),
                                "generation_job": job["name"], "requested_by": row.get("created_by_user") or "",
                                "status": "Approved" if decision == "approve" else "Rejected"})
        if decision == "reject":
            self._discard_draft({**job, "asset": asset, "revision": int(revision)}, "rejected")
            self.repo.update_job(job["name"], status="cancelled", error_code="rejected")
            self._refresh_parent(job)
            self.repo.commit()
        else:
            self.repo.update_job(job["name"], status="uploading", drive_upload_status="Uploading")
            self.repo.commit()
            self._upload(job)
        return self._view(self._asset(company, asset))

    def _decide_stored(self, company: str, user: str, asset: str, row: dict, decision: str, comment: str) -> MediaAssetView:
        """Approve or reject a version that is already saved in Drive (a Canva export): record it, nothing to upload."""
        revision, now = int(row["revision"]), _iso(self.now())
        self.storage.get_reference(company, row["drive_file_id"])           # tenant check on the Drive file
        self.repo.add_approval({"company": company, "asset": asset, "revision": revision, "decision": decision,
                                "decided_by": user, "decided_on": now, "comment": clean(comment, 500),
                                "generation_job": "", "requested_by": row.get("created_by_user") or "",
                                "status": "Approved" if decision == "approve" else "Rejected"})
        if decision == "approve":
            self.repo.update_revision(asset, revision, approval_status="approved", approved_by=user, approved_on=now)
            self.repo.update_asset(asset, drive_file_id=row["drive_file_id"], checksum_sha256=row["checksum_sha256"],
                                   mime_type=row["mime_type"], approval_status="approved", current_revision=revision)
        else:
            self.repo.update_revision(asset, revision, approval_status="rejected")
        self.repo.commit()
        return self._view(self._asset(company, asset))

    def _prepare_upload(self, company: str, job: dict) -> None:
        if self.storage.connection_status(company) != "connected":
            raise StorageNotConnected("Connect your Google Drive before approving pictures.", "drive not connected",
                                      code="storage_not_connected")
        proc = job.get("processing_job")
        snap = self.repo.processing_store().load(proc) if proc else None
        if not snap or snap.company != company or not snap.temp_file:
            raise ValidationFailed("This draft is no longer available. Please create it again.", "no temp file")
        if not self.workspaces.file_path(snap.name, snap.temp_file).is_file():
            raise ValidationFailed("This draft expired. Please create it again.", "temp file gone")
        purpose = {"carousel": PURPOSE_CAROUSELS, "video": PURPOSE_VIDEOS}.get(job["asset_type"], PURPOSE_IMAGES)
        folder = self.storage.ensure_folder(company, purpose, self._campaign(job.get("campaign")))
        self.repo.set_processing_fields(proc, output_folder_id=folder.folder_id)

    def _upload(self, job: dict) -> None:
        """Run or resume the Drive stages for an approved job. A failure keeps the temp file and can be retried."""
        proc, company = job["processing_job"], job["company"]
        with rl.run_scope(self._recorder(job)):
            return self._upload_steps(job, proc, company)

    def _upload_steps(self, job: dict, proc: str, company: str) -> None:
        snap = run_drive_stages(proc, company, self.repo.processing_store(), self.storage, self.workspaces,
                                self._commit_metadata)
        rl.note(rl.KIND_UPLOAD, "Saved to Google Drive" if snap.status == s.COMPLETED else "Saving to Google Drive did not finish",
                "Approved, saved and checked in your Google Drive." if snap.status == s.COMPLETED
                else "It will be retried; your approval is recorded.", rl.DONE if snap.status == s.COMPLETED else rl.FAILED)
        if snap.status == s.COMPLETED:
            self.repo.update_job(job["name"], status="completed", error_code="", error_message="",
                                 drive_upload_status="Verified")
        else:
            self.repo.update_job(job["name"], status="failed", error_code=snap.error_code or "storage_upload_failed",
                                 error_message="Saving to Google Drive did not finish. It will be retried; "
                                               "your approval is recorded.", drive_upload_status="Failed",
                                 error_details=str(snap.extra.get("error_detail", ""))[:300])
            if snap.attempts < MAX_ATTEMPTS:
                self._enqueue(job["name"], f"upload-{snap.attempts}")
        self.repo.commit()
        self._refresh_parent(job)

    def _commit_metadata(self, snap: JobSnapshot) -> None:
        """Called by the Drive pipeline after verification. Idempotent: it may run again after a crash."""
        job_id = self.repo.find_job_by_processing(snap.name)
        job = self.repo.get_job(job_id) if job_id else None
        if not job or job["company"] != snap.company:
            raise PermissionDenied("That job cannot be found.", "metadata commit: job mismatch")
        approval = self.repo.get_approval(job["asset"], job["revision"])
        if not approval or approval["decision"] != "approve":
            raise ValidationFailed("There is no approval for this picture.", "metadata commit without approval")
        stored = self.repo.get_revision(job["asset"], job["revision"]) or {}
        self.repo.update_revision(job["asset"], job["revision"], drive_file_id=snap.output_drive_file_id,
                                  checksum_sha256=snap.expected_sha256, approval_status="approved",
                                  approved_by=approval["decided_by"], approved_on=approval["decided_on"],
                                  drive_folder_id=snap.folder_id)
        self.repo.update_asset(job["asset"], drive_file_id=snap.output_drive_file_id,
                               checksum_sha256=snap.expected_sha256, mime_type=snap.mime_type,
                               filename=snap.temp_file, approval_status="approved", current_revision=job["revision"],
                               drive_folder_id=snap.folder_id, file_size=int(stored.get("size_bytes") or 0))

    def retry_job(self, company: str, user: str, job_id: str) -> MediaJobRef:
        """Resume a Drive save that failed (the approval is already recorded)."""
        self._guard(company, user, "approve")
        job = self._job(company, job_id)
        if not self._can_retry_upload(job):
            raise ValidationFailed("Nothing to retry for this job.", "not retryable")
        self.repo.update_job(job_id, status="uploading")
        self._upload(job)
        return self._ref(self._job(company, job_id))

    def run_upload(self, job_id: str) -> str:
        """RQ worker for an automatic upload retry. Re-checks the approver's permission first."""
        job = self.repo.get_job(job_id)
        if not job or not job.get("processing_job") or not self._can_retry_upload(job):
            return "skipped"
        approval = self.repo.get_approval(job.get("asset") or "", job.get("revision") or 0)
        if not approval or approval["decision"] != "approve":
            return "skipped"
        try:
            self._guard(job["company"], approval["decided_by"], "approve")
        except SalesAgentError:
            return "denied"
        self.repo.update_job(job_id, status="uploading")
        self._upload(job)
        return "done"


    # ------------------------------------------------------------------ references, sizes, logo, packs (blueprint 7.1, 7.3)

    def register_reference(self, company: str, user: str, drive_file_id: str, role: str = "reference",
                           campaign: str | None = None, label: str = "") -> MediaAssetView:
        """Use a picture the person picked in their Drive (a product photograph, the brand logo, any reference) as a
        reference asset. The file is not copied: the asset keeps only its Drive file ID and facts. Registering the same
        Drive file again returns the same asset."""
        self._guard(company, user, "create")
        if role not in REFERENCE_ROLES:
            raise ValidationFailed("Choose product photograph, logo or other reference.", f"role {role!r}")
        finder = getattr(self.repo, "find_asset_by_drive_file", None)
        existing = finder(company, drive_file_id) if finder else None
        if existing and existing["company"] == company:
            return self._view(existing)
        picked = self.storage.adopt_file(company, drive_file_id)
        data = bytearray()
        for chunk in self.storage.open_stream(company, picked.file_id):
            data += chunk
            if len(data) > MAX_REFERENCE_BYTES:
                raise ValidationFailed("That picture is too large to use as a reference.", "reference too large")
        facts = check_image(bytes(data), "1:1", min_side=1)[0]
        if facts is None:
            raise ValidationFailed("That file is not a usable picture.", "reference not an image")
        campaign_id = self._campaign(campaign) if campaign else ""
        now = _iso(self.now())
        asset = self.repo.create_asset({
            "company": company, "asset_type": "image", "campaign": campaign_id,
            "filename": clean(label, 120) or picked.name, "mime_type": facts.mime, "drive_file_id": picked.file_id,
            "checksum_sha256": facts.sha256, "current_revision": 1, "approval_status": "approved",
            "created_by_user": user, "file_size": facts.size, "drive_folder_id": picked.folder_id,
            "origin": "uploaded", "reference_role": role, "human_review_required": 0})
        self.repo.create_revision({
            "company": company, "asset": asset, "revision": 1, "approval_status": "approved",
            "drive_file_id": picked.file_id, "checksum_sha256": facts.sha256, "mime_type": facts.mime,
            "size_bytes": facts.size, "width": facts.width, "height": facts.height, "quality_status": "not_run",
            "created_by_user": user, "approved_by": user, "approved_on": now, "drive_folder_id": picked.folder_id,
            "change_description": f"Picked from Google Drive as a {role} reference.", "operation": "upload"})
        self.repo.commit()
        return self._view(self._asset(company, asset))

    def _create_derived(self, company: str, user: str, record: dict, operation: str, details: dict, pack: str,
                        label: str, aspect: str, idempotency_key: str | None) -> MediaJobRef:
        if idempotency_key:
            found = self.repo.find_job_by_key(company, idempotency_key)
            if found:
                return self._ref(self._job(company, found))
        trace = uuid.uuid4().hex
        name = self.repo.create_job({
            "company": company, "requested_by": user, "campaign": record.get("campaign") or "", "language": "English",
            "aspect_ratio": aspect, "provider_tier": "standard", "budget_limit": 0, "asset_type": "image",
            "brief": clean(label, 300), "status": "queued", "trace_id": trace, "provider": "local", "model": "pillow",
            "source_asset": record["name"], "operation": operation, "pack_id": pack, "estimated_cost": 0,
            "request_details": json.dumps(details), "idempotency_key": idempotency_key or ""})
        self._enqueue(name, "generate")
        return MediaJobRef(job_id=name, status="queued", estimated_cost=0.0, approval_required=True, trace_id=trace)

    def create_resize(self, company: str, user: str, asset: str, targets: list[str], method: str = "auto",
                      idempotency_key: str | None = None) -> list[MediaJobRef]:
        """New platform-size copies of a picture saved in Drive (``targets``: size keys or a platform such as
        "instagram"). Each size is a NEW picture (a variation asset linked to the original), checked and approved like
        any other; the original is never overwritten. Free: no image service is called."""
        self._guard(company, user, "create")
        record = self._asset(company, asset)
        if not self._latest_stored(asset):
            raise ValidationFailed("Only a picture saved in Google Drive can be resized.", "no stored revision")
        sizes = imaging.expand_targets(targets)
        pack = uuid.uuid4().hex[:12]
        refs = []
        for size in sizes:
            key = f"{idempotency_key}:{size.key}" if idempotency_key else None
            refs.append(self._create_derived(company, user, record, "resize", {"preset": size.key, "method": method},
                                             pack, f"{size.label} ({size.width}x{size.height})", size.aspect, key))
        self.repo.commit()
        return refs

    def create_logo_overlay(self, company: str, user: str, asset: str, logo_asset: str | None = None,
                            position: str | None = None, idempotency_key: str | None = None) -> MediaJobRef:
        """Put the customer's own logo on a saved picture, inside the brand's safe margin. The result is a new picture
        awaiting approval. The logo is the file from the brand profile, or a reference asset registered as a logo."""
        self._guard(company, user, "create")
        record = self._asset(company, asset)
        if not self._latest_stored(asset):
            raise ValidationFailed("Only a picture saved in Google Drive can get a logo.", "no stored revision")
        _rules, brand = self._brand(company)
        if logo_asset:
            self._check_references(company, [logo_asset])
        elif not brand.get("logo_drive_file_id"):
            raise ValidationFailed("Add your logo first: register a logo picture or set it in the brand profile.",
                                   "no logo configured")
        where = position or brand.get("logo_position") or imaging.DEFAULT_LOGO_POSITION
        if where not in imaging.LOGO_POSITIONS:
            raise ValidationFailed("Choose where the logo goes.", f"position {where!r}")
        details = {"logo_asset": logo_asset or "", "position": where,
                   "scale_pct": float(brand.get("logo_scale_pct") or imaging.DEFAULT_LOGO_SCALE),
                   "margin_pct": float(brand.get("logo_margin_pct") or imaging.DEFAULT_LOGO_MARGIN)}
        ref = self._create_derived(company, user, record, "logo_overlay", details, uuid.uuid4().hex[:12],
                                   "Logo added", "1:1", idempotency_key)
        self.repo.commit()
        return ref

    def _read_stored(self, company: str, file_id: str, limit: int) -> bytes:
        data = bytearray()
        for chunk in self.storage.open_stream(company, file_id):
            data += chunk
            if len(data) > limit:
                raise ValidationFailed("A picture is too large to edit.", "derived source too large")
        return bytes(data)

    def _run_derived(self, job: dict) -> str:
        """RQ worker for resize and logo jobs: read the Drive original, process in the job workspace, record a new
        picture awaiting approval. Same guards as generation; no provider call and no spend."""
        job_id, company, user = job["name"], job["company"], job["requested_by"]
        try:
            self._guard(company, user, "create")
        except SalesAgentError as exc:
            self._stop(job, exc, release=False)
            return "failed"
        if job.get("cancel_requested"):
            self._stop(job, SalesAgentError("Cancelled.", code="cancelled"), release=False, status="cancelled")
            return "cancelled"
        self.repo.update_job(job_id, status="generating")
        self.repo.commit()
        try:
            self._derive(job)
        except SalesAgentError as exc:
            self._stop(job, exc, release=False, status="cancelled" if exc.code == "cancelled" else "failed")
            return "cancelled" if exc.code == "cancelled" else "failed"
        except Exception as exc:  # noqa: BLE001
            self._log_error(f"Media job {job_id} failed", exc)
            self._stop(job, SalesAgentError(GENERIC_ERROR, type(exc).__name__, code="error"), release=False)
            return "failed"
        self._refresh_parent(job)
        return "needs_review"

    def _derive(self, job: dict) -> None:
        job_id, company = job["name"], job["company"]
        details = json.loads(job.get("request_details") or "{}")
        rules, brand = self._brand(company)
        source = self._asset(company, job["source_asset"])
        stored = self._latest_stored(source["name"])
        if not stored:
            raise ValidationFailed("The original picture is not saved in Google Drive.", "source not stored")
        base = self._read_stored(company, stored["drive_file_id"], self.settings.derived_max_bytes)
        proc = self.repo.create_processing_job(company, f"media:{job_id}")
        self.repo.update_job(job_id, processing_job=proc, workspace_ref=proc)
        store = self.repo.processing_store()
        advance(store, store.load(proc), s.GENERATING)
        if (self.repo.get_job(job_id) or {}).get("cancel_requested"):
            raise SalesAgentError("Cancelled.", code="cancelled")
        logo_applied = False
        if job["operation"] == "resize":
            size = imaging.preset(details["preset"])
            background = imaging.dominant_background(base)
            data, mime, method = imaging.resize_to_preset(base, size, details.get("method") or "auto", background)
            label, aspect = size.label, size.aspect
            change = f"Resized to {size.label} ({size.width}x{size.height}) by {method.replace('_', ' ')}."
            skill = self.skills.get("social-resizer")
            extra = {"variant_label": size.label, "preset": size.key, "source_revision": stored["revision"]}
        else:
            logo_file = brand.get("logo_drive_file_id") or ""
            if details.get("logo_asset"):
                logo_row = self._latest_stored(self._asset(company, details["logo_asset"])["name"])
                logo_file = (logo_row or {}).get("drive_file_id") or ""
            if not logo_file:
                raise ValidationFailed("The logo is not saved in Google Drive.", "logo not stored")
            self.storage.get_reference(company, logo_file)          # tenant check on the Drive file
            logo = self._read_stored(company, logo_file, MAX_REFERENCE_BYTES)
            data, mime = imaging.overlay_logo(base, logo, details["position"], details["scale_pct"],
                                              details["margin_pct"])
            label, aspect, logo_applied = "With logo", job["aspect_ratio"], True
            change = (f"Logo placed {details['position'].replace('_', ' ')} inside a "
                      f"{details['margin_pct']:g}% safe margin.")
            skill = self.skills.get("brand-compliance-checker")
            extra = {"variant_label": label, "source_revision": stored["revision"]}
        known = self.repo.known_hashes(company)
        facts, report = check_image(data, aspect, known, rules.colours if rules else [], False,
                                    self.settings.min_side, logo_applied=logo_applied)
        if facts is None:
            raise ProviderRejected("The picture could not be prepared. Please try again.", "unusable derived output")
        revision = 1
        filename = f"media-{job_id}-r{revision}.{EXTENSIONS[facts.mime]}"
        self.workspaces.write(proc, filename, [data])
        self.repo.set_processing_fields(proc, temp_file=filename, mime_type=facts.mime, expected_sha256=facts.sha256)
        snap = store.load(proc)
        advance(store, snap, s.TEMPORARY_OUTPUT)
        advance(store, snap, s.QUALITY_CHECK)
        status = "failed" if not report.passed else "needs_attention" if report.notes() else "passed"
        notes = "\n".join(report.notes())
        approval = "draft" if status == "failed" else "pending_approval"

        asset = self._record_revision(job, revision, facts, filename, status, notes, approval, _LOCAL, skill.pin, report,
                                      origin="derived", change=change, extra=extra)
        self.budget_store.add(bud.UsageRow("", company, job_id, self._period(), "local", "pillow", 0.0, 0.0,
                                           bud.RECONCILED, 1.0, "operation", "USD", "processing",
                                           resolution=f"{facts.width}x{facts.height}"))
        self.repo.update_job(job_id, status="quality_check")
        self.repo.update_job(job_id, status="needs_review", asset=asset, revision=revision, quality_status=status,
                             quality_notes=notes, drive_upload_status="Pending")
        self.repo.commit()

    def export_carousel(self, company: str, user: str, job_id: str) -> dict:
        """Every slide of a carousel as its own saved picture, in slide order, with the file name to download it under.
        Nothing is copied: ``drive_file_id`` is the canonical reference. ``ready`` is True once every slide is approved
        and saved in Drive."""
        self._guard(company, user, "view")
        job = self._job(company, job_id)
        if not self._is_parent(job):
            raise ValidationFailed("That is not a carousel.", "not a carousel job")
        slides = []
        for kid in sorted(self.repo.children(job_id), key=lambda k: k.get("slide_no") or 0):
            row = self._asset(company, kid["asset"]) if kid.get("asset") else None
            view = self._view(row) if row else None
            slides.append({"slide": kid.get("slide_no"), "job_id": kid["name"], "status": kid["status"],
                           "asset": kid.get("asset") or None,
                           "approval_status": view.approval_status if view else None,
                           "drive_file_id": view.drive_file_id if view else "",
                           "export_name": slide_export_name(job.get("campaign") or "carousel", kid.get("slide_no") or 0,
                                                            view.mime_type if view else "image/png"),
                           "human_review_required": bool(view and view.extra.get("human_review_required"))})
        ready = bool(slides) and all(x["approval_status"] == "approved" and x["drive_file_id"] for x in slides)
        return {"job_id": job_id, "campaign": job.get("campaign") or None, "slides": slides, "ready": ready}

    def campaign_pack(self, company: str, user: str, campaign: str) -> dict:
        """The campaign pack: its carousels, size variations and pictures grouped, with what is approved and what still
        needs a person (see ``media.pack.build_pack_manifest``)."""
        self._guard(company, user, "view")
        campaign = self._campaign(campaign)
        views = [v for v in (self._view(r) for r in self.repo.list_assets(company, campaign, None, 200))
                 if (v.extra or {}).get("reference_role") is None]
        return build_pack_manifest(campaign, views)

    # ------------------------------------------------------------------ recovery (scheduler)

    def recover_stale(self) -> dict:
        """Jobs whose worker died: queued ones are enqueued again, generating ones fail and free their reservation."""
        now = self.now()
        out = {"requeued": 0, "failed": 0}
        for job in self.repo.stale_jobs(("queued",), now - self.settings.stale_queued_seconds):
            self._enqueue(job["name"], "generate")
            out["requeued"] += 1
        for job in self.repo.stale_jobs(("generating",), now - self.settings.stale_generating_seconds):
            self._stop(job, Timeout("The picture took too long and was stopped. Please try again.", "stale job"),
                       release=not self._billed(job["name"]))
            out["failed"] += 1
        return out


class SizedStream:
    """A file's bytes plus its length, so a player can be told where it is and skip around (iPhones require it)."""

    def __init__(self, chunks: Iterator[bytes], size: int | None):
        self._chunks = chunks
        self.size = int(size) if size else None

    def __iter__(self) -> Iterator[bytes]:
        return iter(self._chunks)


def _file_chunks(path) -> Iterator[bytes]:
    with open(path, "rb") as handle:
        yield from iter(lambda: handle.read(CHUNK), b"")


# --------------------------------------------------------------------------- Frappe wiring and job entry points

def build_media_service() -> MediaStudioService:
    """The service wired to Frappe, Drive and the configured providers. Imports Frappe lazily."""
    from reckon_sales_agent.media.frappe_ports import build

    return build()


def run_media_job(media_job: str, kind: str = "generate") -> None:
    """RQ job: ``frappe.enqueue("reckon_sales_agent.media.service.run_media_job", media_job=..., kind=...)``."""
    service = build_media_service()
    if kind == "generate":
        service.run_generation(media_job)
    else:
        service.run_upload(media_job)


def sweep() -> None:
    """Scheduler job (the lead registers it in hooks.py): recover jobs whose worker died."""
    build_media_service().recover_stale()


__all__ = ["MediaStudioService", "MediaSettings", "build_media_service", "run_media_job", "sweep"]
