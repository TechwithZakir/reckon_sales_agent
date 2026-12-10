"""Video cost estimate, reservation, settlement and drift (RSA-707, pure over the Phase 3 ``BudgetStore``).

A video job reserves one ledger row per cost line (each scene, the voice, the transcription, the render) under the
usage key ``<job>#<line>``. Reserving happens once, when the storyboard is approved, and is all-or-nothing. Every job
outcome ends with each row either reconciled (money was spent: actual cost) or released (nothing billable happened):
``settle_line`` after a provider call succeeds, ``release_unbilled`` on failure or cancellation, ``settle_rest`` when the
job finishes. ``drift_report`` compares estimate with actual per line for the usage page.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from reckon_sales_agent.contracts.errors import BudgetExceeded
from reckon_sales_agent.contracts.video import Storyboard
from reckon_sales_agent.media import budget as bud
from reckon_sales_agent.providers.video_registry import VideoModelEntry

DRIFT_WARN = 0.25            # relative actual-versus-estimate difference worth showing
RENDER_PER_SECOND = 0.0      # own-server render: no vendor charge; the line exists so the render is tracked


@dataclass(frozen=True)
class CostLine:
    key: str                  # scene-3, voice, stt, render
    kind: str                 # scene | voice | stt | render
    provider: str
    model: str
    quantity: float
    unit: str
    unit_price: float
    estimate: float
    scene_no: int | None = None


@dataclass
class CostPlan:
    lines: list[CostLine] = field(default_factory=list)

    @property
    def total(self) -> float:
        return round(sum(line.estimate for line in self.lines), 6)

    def line(self, key: str) -> CostLine | None:
        return next((x for x in self.lines if x.key == key), None)


def narration_chars(storyboard: Storyboard) -> int:
    return sum(len(s.narration.strip()) for s in storyboard.scenes)


def plan_cost(storyboard: Storyboard, video: VideoModelEntry, tts: VideoModelEntry | None,
              stt: VideoModelEntry | None, render_per_second: float = RENDER_PER_SECOND) -> CostPlan:
    plan = CostPlan()
    price = video.unit_price()
    for scene in storyboard.scenes:
        plan.lines.append(CostLine(f"scene-{scene.no}", "scene", video.spec.provider, video.spec.model, scene.seconds,
                                   "second", price, round(price * scene.seconds, 6), scene.no))
    seconds = round(sum(s.seconds for s in storyboard.scenes), 3)
    chars = narration_chars(storyboard)
    if tts is not None and chars:
        p = tts.unit_price()
        plan.lines.append(CostLine("voice", "voice", tts.spec.provider, tts.spec.model, chars, "character", p,
                                   round(p * chars, 6)))
        if stt is not None:
            p = stt.unit_price()
            plan.lines.append(CostLine("stt", "stt", stt.spec.provider, stt.spec.model, seconds, "minute", p,
                                       round(p * seconds / 60.0, 6)))
    plan.lines.append(CostLine("render", "render", "local", "ffmpeg", seconds, "second", render_per_second,
                               round(render_per_second * seconds, 6)))
    return plan


def usage_key(job: str, key: str) -> str:
    return f"{job}#{key}"


def reserve_plan(store: bud.BudgetStore, company: str, job: str, period: str, plan: CostPlan, monthly_limit: float,
                 job_limit: float | None = None) -> dict[str, str]:
    """Reserve every line or none. Returns line key -> usage row name. Raises BudgetExceeded."""
    if job_limit is not None and plan.total > job_limit + bud.EPSILON:
        raise BudgetExceeded("The estimated cost is above the spending limit you set.", "job limit")
    made: dict[str, str] = {}
    with store.lock(company):
        try:
            if bud.spent(store, company, period) + _new_total(store, company, job, period, plan) > monthly_limit + bud.EPSILON:
                raise BudgetExceeded("This month's video budget is used up.", "monthly budget")
            for line in plan.lines:
                made[line.key] = bud.reserve(store, company, usage_key(job, line.key), period, line.provider, line.model,
                                             line.estimate, monthly_limit)
                _describe(store, made[line.key], line)
        except Exception:
            for name in made.values():
                bud.release(store, name)
            raise
    return made


def _new_total(store, company, job, period, plan) -> float:
    held = {r.job for r in store.rows(company, period) if r.status != bud.RELEASED}
    return round(sum(x.estimate for x in plan.lines if usage_key(job, x.key) not in held), 6)


def _describe(store: bud.BudgetStore, name: str, line: CostLine) -> None:
    store.update(name, quantity=line.quantity, unit=line.unit)


def reserve_line(store: bud.BudgetStore, company: str, job: str, period: str, line: CostLine, monthly_limit: float,
                 attempt: int) -> str:
    """A new reservation for one line (a scene retry): the key carries the attempt so it never reuses a settled row."""
    key = f"{line.key}-try{attempt}"
    name = bud.reserve(store, company, usage_key(job, key), period, line.provider, line.model, line.estimate,
                       monthly_limit)
    _describe(store, name, line)
    return name


def settle_line(store: bud.BudgetStore, usage: str, actual: float, provider: str | None = None,
                model: str | None = None) -> bud.UsageRow:
    return bud.reconcile(store, usage, actual, provider, model)


def job_rows(store: bud.BudgetStore, company: str, job: str, period: str) -> list[bud.UsageRow]:
    prefix = f"{job}#"
    return [r for r in store.rows(company, period) if r.job.startswith(prefix)]


def release_unbilled(store: bud.BudgetStore, company: str, job: str, period: str) -> int:
    """Free every still-reserved line of the job (failure, cancellation). Settled lines stay: that money was spent."""
    freed = 0
    for row in job_rows(store, company, job, period):
        if row.status == bud.RESERVED:
            bud.release(store, row.name)
            freed += 1
    return freed


def settle_rest(store: bud.BudgetStore, company: str, job: str, period: str) -> int:
    """The job finished: a line that never needed a provider call (the render) settles at its estimate."""
    count = 0
    for row in job_rows(store, company, job, period):
        if row.status == bud.RESERVED:
            bud.reconcile(store, row.name, row.estimated_cost)
            count += 1
    return count


def drift_report(store: bud.BudgetStore, company: str, job: str, period: str) -> dict:
    """Estimate versus actual per line, plus totals. ``open`` counts lines still reserved."""
    lines = []
    for row in job_rows(store, company, job, period):
        done = row.status == bud.RECONCILED
        drift = round(row.actual_cost - row.estimated_cost, 6) if done else 0.0
        share = (drift / row.estimated_cost) if done and row.estimated_cost else 0.0
        lines.append({"key": row.job.split("#", 1)[1], "status": row.status.lower(), "estimate": row.estimated_cost,
                      "actual": row.actual_cost if done else 0.0, "drift": drift, "drifted": abs(share) > DRIFT_WARN})
    settled = [x for x in lines if x["status"] == "reconciled"]
    return {"lines": lines, "estimate": round(sum(x["estimate"] for x in lines if x["status"] != "released"), 6),
            "actual": round(sum(x["actual"] for x in settled), 6),
            "drift": round(sum(x["drift"] for x in settled), 6),
            "open": sum(1 for x in lines if x["status"] == "reserved"),
            "released": sum(1 for x in lines if x["status"] == "released")}
