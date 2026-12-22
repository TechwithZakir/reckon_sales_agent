"""Frappe side of the media run log: steps in Media Run Log, totals on the job, Company totals, and the AI usage sink.

Everything is scoped by the Company the server knows (the job's own Company), never one sent by a browser. Writes use
``ignore_permissions`` because only the server writes the log; reads go through ``steps_for`` / ``company_summary`` after
the caller (an API endpoint or the form) has checked the person's Company and role.
"""

from __future__ import annotations

import frappe
from frappe.utils import get_datetime

from reckon_sales_agent.media import runlog as rl

LOG = "Media Run Log"
MEDIA_JOB, VIDEO_JOB = "Media Generation Job", "Video Generation Job"
RUN_TYPES = (MEDIA_JOB, VIDEO_JOB)
STEP_FIELDS = ["name", "seq", "kind", "title", "detail", "status", "provider", "model", "effort", "feature", "input_tokens",
               "output_tokens", "cache_read_tokens", "cache_write_tokens", "cost_usd", "duration_ms", "started_at",
               "ended_at", "attempt"]


def _epoch(value) -> float:
    try:
        return get_datetime(value).timestamp() if value else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def _row_to_step(row) -> rl.Step:
    cost = row.get("cost_usd")
    step = rl.Step(row.get("kind") or rl.KIND_NOTICE, row.get("title") or "", row.get("detail") or "", row.get("status") or rl.INFO,
                   row.get("provider") or "", row.get("model") or "", row.get("effort") or "", row.get("feature") or "",
                   int(row.get("input_tokens") or 0), int(row.get("output_tokens") or 0), int(row.get("cache_read_tokens") or 0),
                   int(row.get("cache_write_tokens") or 0), None if cost is None and row.get("kind") == rl.KIND_AI else float(cost or 0),
                   int(row.get("duration_ms") or 0), _epoch(row.get("started_at")), _epoch(row.get("ended_at")),
                   int(row.get("attempt") or 1))
    step.seq, step.name = int(row.get("seq") or 0), row.get("name") or ""
    return step


class FrappeRunStore:
    """``rl.RunStore`` over the Media Run Log DocType."""

    def add_step(self, company, run_doctype, run_name, user, step: rl.Step) -> str:
        seq = int(frappe.db.sql("select coalesce(max(seq), 0) from `tabMedia Run Log` where company = %s and run_doctype <=> %s "
                                "and run_name <=> %s", (company, run_doctype or None, run_name or None))[0][0] or 0) + 1
        doc = frappe.get_doc({
            "doctype": LOG, "company": company, "run_doctype": run_doctype or None, "run_name": run_name or None, "seq": seq,
            "kind": step.kind, "status": step.status, "title": step.title, "detail": step.detail, "provider": step.provider,
            "model": step.model, "effort": step.effort, "feature": step.feature, "attempt": step.attempt,
            "input_tokens": step.input_tokens, "output_tokens": step.output_tokens,
            "cache_read_tokens": step.cache_read_tokens, "cache_write_tokens": step.cache_write_tokens,
            "cost_usd": step.cost_usd, "duration_ms": step.duration_ms,
            "started_at": _dt(step.started_at), "ended_at": _dt(step.ended_at), "requested_by": user or None})
        doc.flags.ignore_permissions = True
        doc.insert(ignore_permissions=True)
        return doc.name

    def update_step(self, name: str, **fields) -> None:
        allowed = {k: v for k, v in fields.items() if k in ("detail", "status", "title", "cost_usd")}
        if "detail" in allowed:
            allowed["detail"] = rl.redact(allowed["detail"])
        if allowed:
            frappe.db.set_value(LOG, name, allowed, update_modified=False)

    def steps(self, company, run_doctype, run_name) -> list[rl.Step]:
        names = [run_name]
        if run_doctype == MEDIA_JOB and run_name:
            names += frappe.get_all(MEDIA_JOB, filters={"parent_job": run_name, "company": company}, pluck="name")
        rows = frappe.get_all(LOG, filters={"company": company, "run_doctype": run_doctype, "run_name": ["in", names]},
                              fields=STEP_FIELDS, order_by="started_at asc, seq asc", limit=2000)
        return [_row_to_step(r) for r in rows]

    def save_totals(self, run_doctype, run_name, t: rl.RunTotals) -> None:
        if run_doctype not in RUN_TYPES or not run_name:
            return
        values = {"ai_models": t.models[:900], "ai_calls": t.ai_calls, "ai_input_tokens": t.input_tokens,
                  "ai_output_tokens": t.output_tokens, "ai_cache_tokens": t.cache_tokens, "ai_cost": t.ai_cost,
                  "total_run_cost": t.total_cost, "price_missing_calls": t.price_missing, "retry_count": t.retries,
                  "revision_count": t.revisions, "run_started": _dt(t.started_at) if t.started_at else None,
                  "run_finished": _dt(t.finished_at) if t.finished_at else None, "run_seconds": t.seconds}
        frappe.db.set_value(run_doctype, run_name, values, update_modified=False)
        if run_doctype == MEDIA_JOB:                                  # a slide's numbers also count in its carousel
            parent = frappe.db.get_value(MEDIA_JOB, run_name, "parent_job")
            if parent:
                company = frappe.db.get_value(MEDIA_JOB, parent, "company")
                frappe.db.set_value(MEDIA_JOB, parent, _parent_values(company, parent), update_modified=False)


def _parent_values(company: str, parent: str) -> dict:
    t = rl.totals(FrappeRunStore().steps(company, MEDIA_JOB, parent))
    return {"ai_models": t.models[:900], "ai_calls": t.ai_calls, "ai_input_tokens": t.input_tokens,
            "ai_output_tokens": t.output_tokens, "ai_cache_tokens": t.cache_tokens, "ai_cost": t.ai_cost,
            "total_run_cost": t.total_cost, "price_missing_calls": t.price_missing, "retry_count": t.retries,
            "revision_count": t.revisions, "run_started": _dt(t.started_at) if t.started_at else None,
            "run_finished": _dt(t.finished_at) if t.finished_at else None, "run_seconds": t.seconds}


def _dt(epoch: float):
    import datetime

    return datetime.datetime.fromtimestamp(epoch) if epoch else None


def _log_error(title: str, exc: Exception) -> None:
    frappe.log_error(title=title, message=type(exc).__name__)       # class name only: never the SDK message


def recorder_for(company: str, run_doctype: str, run_name: str, user: str = "") -> rl.RunRecorder:
    return rl.RunRecorder(FrappeRunStore(), company, run_doctype, run_name, user, on_error=_log_error)


def _company_recorder(company: str) -> rl.RunRecorder | None:
    """For an AI call made for media with no job yet (a plan preview): a Company-level step."""
    if not company or not frappe.db.exists("Company", company):
        return None
    return recorder_for(company, "", "", frappe.session.user if frappe.session.user != "Guest" else "")


def install() -> None:
    """Called once by ``providers.factory.get_llm``: calls with no job become Company-level steps."""
    rl.set_company_recorder(_company_recorder)


def steps_for(company: str, run_doctype: str, run_name: str) -> list[dict]:
    """The log of one job as plain dicts for the screen (text is escaped by the screen, never trusted)."""
    return [step_view(s) for s in FrappeRunStore().steps(company, run_doctype, run_name)]


def step_view(s: rl.Step) -> dict:
    return {"seq": s.seq, "kind": s.kind, "title": s.title, "detail": s.detail, "status": s.status, "provider": s.provider,
            "model": s.model, "effort": s.effort, "attempt": s.attempt, "input_tokens": s.input_tokens,
            "output_tokens": s.output_tokens, "cache_tokens": s.cache_tokens, "cost_usd": s.cost_usd,
            "cost_text": rl.money(s.cost_usd) if (s.kind == rl.KIND_AI or s.cost_usd) else "", "duration_ms": s.duration_ms,
            "started_at": s.started_at, "ended_at": s.ended_at}


def totals_view(t: rl.RunTotals) -> dict:
    return {"input_tokens": t.input_tokens, "output_tokens": t.output_tokens, "cache_tokens": t.cache_tokens,
            "ai_calls": t.ai_calls, "ai_cost": t.ai_cost, "other_cost": t.other_cost, "total_cost": t.total_cost,
            "total_cost_text": rl.money(t.total_cost), "ai_cost_text": rl.money(t.ai_cost),
            "price_missing": t.price_missing, "models": t.models, "started_at": t.started_at, "finished_at": t.finished_at,
            "seconds": t.seconds, "duration_text": rl.duration(t.seconds), "retries": t.retries, "revisions": t.revisions,
            "failures": t.failures, "steps": t.steps}


def run_log(company: str, run_doctype: str, run_name: str) -> dict:
    """Steps and totals for one job of this Company (the caller has already checked the person may see it)."""
    steps = FrappeRunStore().steps(company, run_doctype, run_name)
    return {"steps": [step_view(s) for s in steps], "totals": totals_view(rl.totals(steps))}


def company_summary(company: str, period: str) -> dict:
    """AI use and cost for one Company and month (YYYY-MM), from the log: totals and per model."""
    rows = frappe.db.sql(
        "select model, count(*), coalesce(sum(input_tokens),0), coalesce(sum(output_tokens),0), "
        "coalesce(sum(cache_read_tokens + cache_write_tokens),0), coalesce(sum(cost_usd),0), "
        "coalesce(sum(case when cost_usd is null then 1 else 0 end),0) "
        "from `tabMedia Run Log` where company = %s and kind = 'AI call' and date_format(started_at, '%%Y-%%m') = %s "
        "group by model", (company, period))
    by_model = [{"model": r[0] or "unknown", "calls": int(r[1]), "input_tokens": int(r[2]), "output_tokens": int(r[3]),
                 "cache_tokens": int(r[4]), "cost": round(float(r[5]), 6)} for r in rows]
    return {"ai_calls": sum(m["calls"] for m in by_model), "ai_input_tokens": sum(m["input_tokens"] for m in by_model),
            "ai_output_tokens": sum(m["output_tokens"] for m in by_model), "ai_cost": round(sum(m["cost"] for m in by_model), 6),
            "ai_cost_text": rl.money(sum(m["cost"] for m in by_model)), "by_model": by_model,
            "price_missing": sum(int(r[6]) for r in rows)}
