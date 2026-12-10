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
from reckon_sales_agent.media import budget as bud
from reckon_sales_agent.media.approval import check_can_decide
from reckon_sales_agent.media.brand import BrandRules
from reckon_sales_agent.media.carousel import DEFAULT_SLIDES, CarouselPlan, plan_carousel
from reckon_sales_agent.media.ports import MediaChecks, MediaRepo
from reckon_sales_agent.media.prompting import JsonLLM, clean, engineer_prompt
from reckon_sales_agent.media.quality import EXTENSIONS, check_image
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


class MediaStudioService:
    def __init__(self, repo: MediaRepo, checks: MediaChecks, budget_store: bud.BudgetStore, storage, workspaces,
                 provider_factory: Callable[[ImageModelEntry], Any], skills: SkillRegistry,
                 enqueue: Callable[[str, str], None], *, llm: JsonLLM | None = None,
                 settings: MediaSettings | None = None, now: Callable[[], float] = time.time,
                 log_error: Callable[[str, Exception], None] | None = None):
        self.repo, self.checks, self.budget_store = repo, checks, budget_store
        self.storage, self.workspaces, self.provider_factory = storage, workspaces, provider_factory
        self.skills, self._enqueue, self.llm = skills, enqueue, llm
        self.settings, self.now = settings or MediaSettings(), now
        self._log_error = log_error or (lambda title, exc: None)

    # ------------------------------------------------------------------ guards and lookups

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
        return route(merge_registry(self.repo.registry_rows()), RouteRequest(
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
        plan = plan_carousel(self.skills, request.brief, request.language, rules, slide_count, self.llm)
        decision = self._route(company, request.provider_tier, request.language, brand,
                               bool(request.reference_asset_ids), None)
        per = decision.primary.price_per_image()
        return {"slides": [x.as_dict() for x in plan.slides], "estimated_cost": round(per * len(plan.slides), 6),
                "per_image": per}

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
            if carousel:
                plan = plan_carousel(self.skills, request.brief, request.language, rules, slide_count, self.llm)
            count = len(plan.slides) if plan else 1
            limit_each = (request.budget_limit / count) if request.budget_limit is not None else None
            decision = self._route(company, request.provider_tier, request.language, brand, bool(references), limit_each)
            per = decision.primary.price_per_image()
            estimate = round(per * count, 6)
            if request.budget_limit is not None and estimate > float(request.budget_limit) + 1e-9:
                raise BudgetExceeded("The estimated cost is above the spending limit you set.", "request limit")
            monthly = float(brand.get("monthly_media_budget") or 0) or self.settings.default_monthly_budget
            trace = uuid.uuid4().hex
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
                    briefs = [(x.number, f"{x.title}. {x.body} {x.image_brief}".strip()) for x in plan.slides]
                else:
                    briefs = [(0, request.brief)]
                for number, brief in briefs:
                    fields = {**common, "asset_type": request.asset_type, "brief": clean(brief, 4000),
                              "estimated_cost": per, "slide_no": number, "parent_job": parent or "",
                              "source_asset": source_asset or "",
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
                   "approved_by": revision.get("approved_by"),
                   "approved_on": str(revision.get("approved_on") or "") or None})

    def list_assets(self, company: str, user: str, campaign: str | None = None, approval_status: str | None = None,
                    limit: int = 50) -> list[MediaAssetView]:
        self._guard(company, user, "view")
        rows = self.repo.list_assets(company, campaign, approval_status, max(1, min(int(limit), 200)))
        return [self._view(r) for r in rows if r["company"] == company]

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
            self.storage.get_reference(company, row["drive_file_id"])      # tenant check now, before streaming starts
            return self.storage.open_stream(company, row["drive_file_id"])
        job = self.repo.get_job(row.get("generation_job") or "")
        snap = self.repo.processing_store().load(job["processing_job"]) if job and job.get("processing_job") else None
        if not snap or snap.company != company or not snap.temp_file:
            raise ValidationFailed("This draft is no longer available. Please create it again.", "no temp file")
        path = self.workspaces.file_path(snap.name, snap.temp_file)
        if not path.is_file():
            raise ValidationFailed("This draft expired. Please create it again.", "temp file gone")
        return _file_chunks(path)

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
        """RQ worker. Idempotent: a duplicate or late run of a job that is not queued does nothing."""
        job = self.repo.get_job(job_id)
        if not job:
            return "missing"
        if job["status"] != "queued":
            return "skipped"
        company, user = job["company"], job["requested_by"]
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

    def _billed(self, job_id: str) -> bool:
        job = self.repo.get_job(job_id) or {}
        row = self.budget_store.get(job.get("usage") or "")
        return bool(row and row.status == bud.RECONCILED)

    def _generate(self, job: dict) -> None:
        job_id, company = job["name"], job["company"]
        rules, brand = self._brand(company)
        reserved = self.budget_store.get(job["usage"])
        reference_bytes = self._read_references(company, _lines(job.get("reference_assets")))
        proc = self.repo.create_processing_job(company, f"media:{job_id}")
        self.repo.update_job(job_id, processing_job=proc)
        store = self.repo.processing_store()
        advance(store, store.load(proc), s.GENERATING)
        # prompt (skill) --------------------------------------------------------------------------------------
        if job.get("source_asset"):
            variation = self.skills.get("image-variation")
            original = json.loads(job["plan"]).get("original_brief", "") if job.get("plan") else ""
            prompt, pins = clean(f"{original} Change: {job['brief']}", 3500), variation.pin
        else:
            engineered = engineer_prompt(self.skills, job["brief"], rules, job["language"], job["aspect_ratio"],
                                         len(reference_bytes), self.llm)
            prompt, pins = engineered.prompt, engineered.skill_pin
        pins = "\n".join(p for p in (job.get("skill_pins"), pins) if p)
        self.repo.update_job(job_id, skill_pins=pins)
        if (self.repo.get_job(job_id) or {}).get("cancel_requested"):
            raise SalesAgentError("Cancelled.", code="cancelled")
        # provider with explicit, logged fallback ----------------------------------------------------------------
        decision = self._route(company, job["provider_tier"], job["language"], brand, bool(reference_bytes),
                               reserved.estimated_cost)
        entry, tried, log = decision.primary, [], []
        while True:
            provider = self.provider_factory(entry)
            try:
                result = provider.generate(prompt, job["aspect_ratio"], reference_bytes)
                break
            except (ProviderUnavailable, Timeout, ProviderRejected) as exc:
                if isinstance(exc, ProviderRejected) and exc.code != "provider_auth":
                    raise                              # a policy refusal would be refused elsewhere too
                tried.append(entry.key)
                step = next_fallback(decision, tried, exc.code)
                if step is None:
                    self.repo.update_job(job_id, fallback_log=json.dumps(log))
                    raise
                entry, record = step
                log.append(record.as_log())
        if log:
            self.repo.update_job(job_id, fallback_log=json.dumps(log))
        self.repo.update_job(job_id, status="quality_check")
        # checks, cost, temporary file ----------------------------------------------------------------------------
        is_fake = entry.spec.provider == "fake"
        known = set() if is_fake else self.repo.known_hashes(company)
        facts, report = check_image(result.data, job["aspect_ratio"], known, rules.colours if rules else [],
                                    bool(rules and rules.logo_required), 16 if is_fake else self.settings.min_side)
        if facts is None:
            raise ProviderRejected("The image service did not return a usable picture. Please try again.",
                                   "unusable output")
        price = entry.price_per_image()
        bud.reconcile(self.budget_store, job["usage"], price, entry.spec.provider, entry.spec.model)
        self.repo.update_job(job_id, actual_cost=price, provider=entry.spec.provider, model=entry.spec.model)
        revision = self.repo.next_revision(job["source_asset"]) if job.get("source_asset") else 1
        filename = f"media-{job_id}-r{revision}.{EXTENSIONS[facts.mime]}"
        self.workspaces.write(proc, filename, [result.data])
        self.repo.set_processing_fields(proc, temp_file=filename, mime_type=facts.mime, expected_sha256=facts.sha256)
        snap = store.load(proc)
        advance(store, snap, s.TEMPORARY_OUTPUT)
        advance(store, snap, s.QUALITY_CHECK)
        status = "failed" if not report.passed else "needs_attention" if report.notes() else "passed"
        notes = "\n".join(report.notes())
        approval = "draft" if status == "failed" else "pending_approval"
        asset = self._record_revision(job, revision, facts, filename, status, notes, approval, entry, pins)
        self.repo.update_job(job_id, status="needs_review", asset=asset, revision=revision, quality_status=status,
                             quality_notes=notes)
        self.repo.commit()

    def _record_revision(self, job, revision, facts, filename, status, notes, approval, entry, pins) -> str:
        if job.get("source_asset"):
            asset = job["source_asset"]
            self.repo.update_asset(asset, current_revision=revision)
        else:
            asset = self.repo.create_asset({
                "company": job["company"], "asset_type": job["asset_type"], "campaign": job.get("campaign") or "",
                "filename": filename, "mime_type": facts.mime, "drive_file_id": "", "checksum_sha256": facts.sha256,
                "current_revision": revision, "approval_status": approval, "created_by_user": job["requested_by"],
                "group_job": job.get("parent_job") or "", "slide_no": job.get("slide_no") or 0})
        self.repo.create_revision({
            "company": job["company"], "asset": asset, "revision": revision, "approval_status": approval,
            "checksum_sha256": facts.sha256, "mime_type": facts.mime, "size_bytes": facts.size, "width": facts.width,
            "height": facts.height, "quality_status": status, "quality_notes": notes, "generation_job": job["name"],
            "provider": entry.spec.provider, "model": entry.spec.model, "skill_pins": pins,
            "created_by_user": job["requested_by"]})
        return asset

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
                                "generation_job": job["name"]})
        if decision == "reject":
            self._discard_draft({**job, "asset": asset, "revision": int(revision)}, "rejected")
            self.repo.update_job(job["name"], status="cancelled", error_code="rejected")
            self._refresh_parent(job)
            self.repo.commit()
        else:
            self.repo.update_job(job["name"], status="uploading")
            self.repo.commit()
            self._upload(job)
        return self._view(self._asset(company, asset))

    def _decide_stored(self, company: str, user: str, asset: str, row: dict, decision: str, comment: str) -> MediaAssetView:
        """Approve or reject a version that is already saved in Drive (a Canva export): record it, nothing to upload."""
        revision, now = int(row["revision"]), _iso(self.now())
        self.storage.get_reference(company, row["drive_file_id"])           # tenant check on the Drive file
        self.repo.add_approval({"company": company, "asset": asset, "revision": revision, "decision": decision,
                                "decided_by": user, "decided_on": now, "comment": clean(comment, 500),
                                "generation_job": ""})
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
        snap = run_drive_stages(proc, company, self.repo.processing_store(), self.storage, self.workspaces,
                                self._commit_metadata)
        if snap.status == s.COMPLETED:
            self.repo.update_job(job["name"], status="completed", error_code="", error_message="")
        else:
            self.repo.update_job(job["name"], status="failed", error_code=snap.error_code or "storage_upload_failed",
                                 error_message="Saving to Google Drive did not finish. It will be retried; "
                                               "your approval is recorded.")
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
        self.repo.update_revision(job["asset"], job["revision"], drive_file_id=snap.output_drive_file_id,
                                  checksum_sha256=snap.expected_sha256, approval_status="approved",
                                  approved_by=approval["decided_by"], approved_on=approval["decided_on"])
        self.repo.update_asset(job["asset"], drive_file_id=snap.output_drive_file_id,
                               checksum_sha256=snap.expected_sha256, mime_type=snap.mime_type,
                               filename=snap.temp_file, approval_status="approved", current_revision=job["revision"])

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
