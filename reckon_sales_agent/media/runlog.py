"""The run log of one media job: what was asked, what came back, what it used and what it cost. Pure: no Frappe.

Every picture, carousel, video or voice job writes ordered *steps*. A step is one thing that happened, in plain words:
an AI call (model, effort, tokens, cost), the picture request, a retry, a quality check, a save to Google Drive. The
totals (tokens, dollars, time, retries) are always worked out from the steps, so the page and the email can never
disagree. Storage is a port (``RunStore``); the Frappe version is ``media.runlog_frappe``.

What a step may hold: counts, model names, plain sentences, and a short excerpt of the person's OWN brief with anything
that looks like a key, token or signed address removed (``redact``). Never a prompt sent to the model, never an answer,
never a key. Log text is shown escaped: treat it as untrusted data.
"""

from __future__ import annotations

import contextvars
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from reckon_sales_agent.providers import usage_capture
from reckon_sales_agent.providers.usage_capture import CallRecord

# --------------------------------------------------------------------------- vocabulary

KIND_AI, KIND_IMAGE, KIND_VIDEO, KIND_VOICE, KIND_CHECK, KIND_RETRY, KIND_REVISION, KIND_UPLOAD, KIND_NOTICE = (
    "AI call", "Picture", "Video", "Voice", "Check", "Retry", "Revision", "Upload", "Notice")
KINDS = (KIND_AI, KIND_IMAGE, KIND_VIDEO, KIND_VOICE, KIND_CHECK, KIND_RETRY, KIND_REVISION, KIND_UPLOAD, KIND_NOTICE)
DONE, FAILED, BLOCKED, INFO = "Done", "Failed", "Blocked", "Info"
STATUSES = (DONE, FAILED, BLOCKED, INFO)
MEDIA_FEATURES = ("media", "video")
MAX_DETAIL = 900
MAX_TITLE = 140

# skill name -> what it does, in words a business user knows
SKILL_TITLES = {
    "image-prompt-engineer": "Writing the picture description",
    "svg-designer": "Drawing the graphic",
    "carousel-planner": "Planning the carousel slides",
    "brand-analyzer": "Reading your brand notes",
    "brand-compliance-checker": "Checking the picture text against your brand rules",
    "social-resizer": "Planning the resize for each platform",
    "creative-quality-checker": "Reviewing the picture quality",
    "storyboard-creator": "Planning the video scenes",
    "voiceover-writer": "Writing the voice-over",
    "subtitle-generator": "Preparing the subtitles",
    "video-quality-checker": "Reviewing the video quality",
    "campaign-strategist": "Planning the campaign pictures",
    "campaign-packager": "Packaging the campaign",
    "product-advertiser": "Writing the product advert",
    "marketing-copywriter": "Writing the marketing text",
    "image-variation": "Preparing the picture change",
}

_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|AIza[0-9A-Za-z_\-]{16,}|ya29\.[0-9A-Za-z_\-]{10,}|Bearer\s+[A-Za-z0-9._\-]{10,}|"
    r"-----BEGIN[^-]*-----|eyJ[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{10,}|"
    r"https?://\S*(?:signature|token|key|secret|expires|credential)=\S*|(?:api[_-]?key|token|secret|password)\s*[:=]\s*\S+)",
    re.IGNORECASE)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def redact(text: str, limit: int = MAX_DETAIL) -> str:
    """Plain text with anything that looks like a key, token or signed address replaced, control characters dropped, cut."""
    clean = _SECRET.sub("[removed]", _CONTROL.sub(" ", str(text or "")))
    clean = " ".join(clean.split())
    return clean if len(clean) <= limit else clean[: max(limit - 1, 0)].rstrip() + "…"


def excerpt(text: str, limit: int = 160) -> str:
    return redact(text, limit)


# --------------------------------------------------------------------------- a step and the totals

@dataclass
class Step:
    kind: str
    title: str
    detail: str = ""
    status: str = DONE
    provider: str = ""
    model: str = ""
    effort: str = ""
    feature: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = 0.0          # None: the model has no price in the table
    duration_ms: int = 0
    started_at: float = 0.0               # epoch seconds
    ended_at: float = 0.0
    attempt: int = 1
    seq: int = 0
    name: str = ""

    def __post_init__(self):
        self.kind = self.kind if self.kind in KINDS else KIND_NOTICE
        self.status = self.status if self.status in STATUSES else INFO
        self.title = redact(self.title, MAX_TITLE)
        self.detail = redact(self.detail)
        self.started_at = self.started_at or time.time()
        self.ended_at = self.ended_at or self.started_at + self.duration_ms / 1000.0

    @property
    def price_missing(self) -> bool:
        return self.cost_usd is None and self.kind == KIND_AI

    @property
    def cache_tokens(self) -> int:
        return self.cache_read_tokens + self.cache_write_tokens


@dataclass
class RunTotals:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_tokens: int = 0
    ai_calls: int = 0
    ai_cost: float = 0.0                  # what the AI calls cost
    other_cost: float = 0.0               # pictures, video and voice from their providers
    total_cost: float = 0.0
    price_missing: int = 0                # AI calls whose model has no price: the cost shown is then a minimum
    models: str = ""                      # "claude-sonnet-5-5 (medium), claude-haiku-5-5 (low)"
    started_at: float = 0.0
    finished_at: float = 0.0
    seconds: float = 0.0                  # first start to last end
    retries: int = 0
    revisions: int = 0
    failures: int = 0
    steps: int = 0


def totals(steps: list[Step]) -> RunTotals:
    """Worked out from the steps only. Cost is rounded to six places so the parts always add up to the whole."""
    t = RunTotals(steps=len(steps))
    models: list[str] = []
    for s in steps:
        t.input_tokens += s.input_tokens
        t.output_tokens += s.output_tokens
        t.cache_tokens += s.cache_tokens
        if s.kind == KIND_AI:
            t.ai_calls += 1
            t.ai_cost += s.cost_usd or 0.0
            t.price_missing += 1 if s.cost_usd is None else 0
            label = f"{s.model} ({s.effort})" if s.model and s.effort else s.model
            if label and label not in models:
                models.append(label)
        else:
            t.other_cost += s.cost_usd or 0.0
        if s.kind == KIND_RETRY:
            t.retries += 1
        if s.kind == KIND_REVISION:
            t.revisions += 1
        if s.status in (FAILED, BLOCKED):
            t.failures += 1
    t.ai_cost, t.other_cost = round(t.ai_cost, 6), round(t.other_cost, 6)
    t.total_cost = round(t.ai_cost + t.other_cost, 6)
    t.models = ", ".join(models)
    if steps:
        t.started_at = min(s.started_at for s in steps)
        t.finished_at = max(s.ended_at for s in steps)
        t.seconds = round(max(t.finished_at - t.started_at, 0.0), 1)
    return t


def merge(parts: list[RunTotals]) -> RunTotals:
    """Totals of several jobs (a carousel and its slides, or a whole Company)."""
    out = RunTotals()
    seen: list[str] = []
    for p in parts:
        for name in ("input_tokens", "output_tokens", "cache_tokens", "ai_calls", "price_missing", "retries", "revisions",
                     "failures", "steps"):
            setattr(out, name, getattr(out, name) + getattr(p, name))
        out.ai_cost += p.ai_cost
        out.other_cost += p.other_cost
        for label in (p.models.split(", ") if p.models else []):
            if label not in seen:
                seen.append(label)
    out.ai_cost, out.other_cost = round(out.ai_cost, 6), round(out.other_cost, 6)
    out.total_cost = round(out.ai_cost + out.other_cost, 6)
    out.models = ", ".join(seen)
    starts = [p.started_at for p in parts if p.started_at]
    ends = [p.finished_at for p in parts if p.finished_at]
    if starts and ends:
        out.started_at, out.finished_at = min(starts), max(ends)
        out.seconds = round(max(out.finished_at - out.started_at, 0.0), 1)
    return out


# --------------------------------------------------------------------------- plain words

def money(value: float | None) -> str:
    """US dollars for people: small amounts keep four places so a fraction of a cent is not shown as $0.00."""
    if value is None:
        return "price not set"
    value = float(value)
    return f"${value:,.2f}" if value >= 1 or value == 0 else f"${value:,.4f}"


def count(value: int) -> str:
    return f"{int(value):,}"


def duration(seconds: float) -> str:
    seconds = max(float(seconds or 0), 0.0)
    if seconds < 1:
        return "under a second"
    if seconds < 90:
        return f"{round(seconds)} seconds"
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s" if rest else f"{minutes} min"


def ai_step_from_call(record: CallRecord, title: str, attempt: int = 1, what: str = "") -> Step:
    """One AI call as a step. ``what`` says what it was asked for, in words (never the prompt itself)."""
    if record.ok:
        detail = f"{what or 'Asked the AI for help.'} It answered."
        status = DONE
    elif record.blocked:
        detail = f"{what or 'Asked the AI for help.'} {record.error or 'The AI account is paused.'}"
        status = BLOCKED
    else:
        detail = f"{what or 'Asked the AI for help.'} It did not work: {record.error or 'no answer.'}"
        status = FAILED
    if record.cost_usd is None:
        detail += " The price of this model is not set, so its cost is not counted."
    return Step(KIND_AI, title, detail, status, record.provider, record.model, record.effort, record.feature,
                record.input_tokens, record.output_tokens, record.cache_read_tokens, record.cache_write_tokens,
                record.cost_usd, record.duration_ms, record.started_at, record.ended_at, attempt)


def step_line(step: Step) -> str:
    """One readable sentence for the plain log / email."""
    bits = [step.title]
    if step.model:
        bits.append(step.model + (f", {step.effort} effort" if step.effort else ""))
    if step.input_tokens or step.output_tokens:
        bits.append(f"{count(step.input_tokens)} in / {count(step.output_tokens)} out")
    if step.kind == KIND_AI or step.cost_usd:
        bits.append(money(step.cost_usd))
    return " · ".join(bits) + f" — {step.status.lower()}"


# --------------------------------------------------------------------------- storage port and the recorder

class RunStore(Protocol):
    def add_step(self, company: str, run_doctype: str, run_name: str, user: str, step: Step) -> str: ...
    def update_step(self, name: str, **fields) -> None: ...
    def steps(self, company: str, run_doctype: str, run_name: str) -> list[Step]: ...
    def save_totals(self, run_doctype: str, run_name: str, t: RunTotals) -> None: ...


class BufferStore:
    """Keeps steps in memory: for work done before its job exists (a carousel plan), copied to the job afterwards."""

    def __init__(self):
        self._steps: list[Step] = []

    def add_step(self, company, run_doctype, run_name, user, step: Step) -> str:
        step.seq = len(self._steps) + 1
        self._steps.append(step)
        return str(step.seq)

    def update_step(self, name: str, **fields) -> None:
        for step in self._steps:
            if str(step.seq) == name:
                for key, value in fields.items():
                    setattr(step, key, redact(value) if key == "detail" else value)

    def steps(self, company, run_doctype, run_name) -> list[Step]:
        return list(self._steps)

    def save_totals(self, run_doctype, run_name, t) -> None:
        return None


class RunRecorder:
    """Writes steps for one job and keeps the job's own totals up to date. Failures here never reach the job."""

    def __init__(self, store: RunStore, company: str, run_doctype: str, run_name: str, user: str = "",
                 on_error: Callable[[str, Exception], None] | None = None):
        self.store, self.company, self.run_doctype, self.run_name, self.user = store, company, run_doctype, run_name, user
        self.on_error = on_error
        self.last: str | None = None

    def add(self, step: Step) -> str | None:
        try:
            self.last = self.store.add_step(self.company, self.run_doctype, self.run_name, self.user, step)
            if self.run_name:
                self.refresh()
            return self.last
        except Exception as exc:  # noqa: BLE001
            if self.on_error:
                self.on_error("Run log step not written", exc)
            return None

    def update_last(self, **fields) -> None:
        if not self.last:
            return
        try:
            self.store.update_step(self.last, **fields)
            if self.run_name:
                self.refresh()
        except Exception as exc:  # noqa: BLE001
            if self.on_error:
                self.on_error("Run log step not updated", exc)

    def refresh(self) -> RunTotals:
        t = totals(self.store.steps(self.company, self.run_doctype, self.run_name))
        self.store.save_totals(self.run_doctype, self.run_name, t)
        return t


# --------------------------------------------------------------------------- the current run (who the next AI call belongs to)

_run: contextvars.ContextVar[RunRecorder | None] = contextvars.ContextVar("rsa_media_run", default=None)
_label: contextvars.ContextVar[tuple[str, int, str] | None] = contextvars.ContextVar("rsa_media_label", default=None)
_company_recorder: Callable[[str], RunRecorder | None] | None = None      # set by the Frappe module: calls with no job


class run_scope:  # noqa: N801
    """``with run_scope(recorder): ...`` every AI call and note inside belongs to this job."""

    def __init__(self, recorder: RunRecorder | None):
        self.recorder = recorder

    def __enter__(self):
        self._token = _run.set(self.recorder)
        return self.recorder

    def __exit__(self, *exc) -> bool:
        _run.reset(self._token)
        return False


class step_label:  # noqa: N801
    """``with step_label("Writing the picture description", attempt=1, what="..."):`` names the AI call made inside."""

    def __init__(self, title: str, attempt: int = 1, what: str = ""):
        self.value = (title, attempt, what)

    def __enter__(self):
        self._token = _label.set(self.value)
        return self

    def __exit__(self, *exc) -> bool:
        _label.reset(self._token)
        return False


def set_company_recorder(factory: Callable[[str], RunRecorder | None] | None) -> None:
    global _company_recorder
    _company_recorder = factory


def current() -> RunRecorder | None:
    return _run.get()


def note(kind: str, title: str, detail: str = "", status: str = DONE, **fields) -> None:
    """Add a step to the current job. Does nothing when no job is running. Never raises."""
    recorder = _run.get()
    if recorder is None:
        return
    recorder.add(Step(kind, title, detail, status, **fields))


def update_last(**fields) -> None:
    recorder = _run.get()
    if recorder is not None:
        recorder.update_last(**fields)


def sink(record: CallRecord) -> None:
    """Registered with ``providers.usage_capture``: an AI call made for media or video becomes a step."""
    recorder = _run.get()
    if recorder is None:
        if record.feature not in MEDIA_FEATURES or not record.company or _company_recorder is None:
            return
        recorder = _company_recorder(record.company)     # a preview or plan made before any job exists
        if recorder is None:
            return
    elif record.company and record.company != recorder.company:
        return                                           # never write a step into another Company's job
    label = _label.get()
    title, attempt, what = label or ("Asking the AI for help", 1, "")
    recorder.add(ai_step_from_call(record, title, attempt, what))


usage_capture.add_sink(sink)
