"""Plain-language view of a picture request made from the post composer (pure functions, no database).

Media Studio keeps the job and its quality checks. The composer only needs to know: still working, ready to use, or
did not work, plus the checks in plain words. Nothing here carries a link, a key or a signed address.
"""
from __future__ import annotations

WORKING = frozenset({"queued", "generating", "quality_check", "uploading"})
READY = frozenset({"needs_review", "completed", "approved", "pending_approval"})
FAILED = frozenset({"failed", "cancelled"})
GENERIC_PROBLEM = "The picture could not be made. Try again in a few minutes, or ask your administrator."


def state_of(status: str) -> str:
    """working, ready or failed. An unknown status counts as working so the screen keeps waiting rather than guessing."""
    status = (status or "").strip().lower()
    if status in READY:
        return "ready"
    if status in FAILED:
        return "failed"
    return "working"


def clean_notes(notes, limit: int = 5) -> list[str]:
    """Quality notes as short plain lines. Anything that looks like a web address or a secret is dropped."""
    out: list[str] = []
    for note in notes or []:
        text = " ".join(str(note).replace("<", " ").replace(">", " ").split())[:200]
        if text and "http" not in text.lower() and "token" not in text.lower() and "key" not in text.lower():
            out.append(text)
        if len(out) >= limit:
            break
    return out


def why_failed(job: dict) -> str:
    """budget, quality, provider or unknown: lets the page say what to do next (the text itself is always plain)."""
    text = " ".join(str(job.get("error") or "").lower().split())
    if "budget" in text or "limit" in text and "month" in text:
        return "budget"
    if str(job.get("quality_status") or "").lower() in ("failed", "rejected", "blocked") or "quality" in text:
        return "quality"
    if text:
        return "provider"
    return "unknown"


PROBLEM_TEXT = {
    "budget": "The picture budget for this month is used up. Ask an administrator to raise it, then try again.",
    "quality": "The picture did not pass the quality checks. Try again, or change the post text first.",
    "provider": GENERIC_PROBLEM,
    "unknown": GENERIC_PROBLEM,
}


def view(job_id: str, kind: str, job: dict, slides: list[dict] | None = None, approvals: dict | None = None) -> dict:
    """What the composer shows for one request. ``job`` is the Media Studio job view; ``slides`` the carousel's slide views."""
    state = state_of(job.get("status") or "")
    pictures: list[dict] = []
    total = len(slides) if slides else 1
    if state == "ready":
        for number, one in enumerate(slides or [job], start=1):
            if one.get("asset") and one.get("revision"):
                pictures.append({"asset": one["asset"], "revision": int(one["revision"]), "kind": "image",
                                 "slide": number if slides else 0,
                                 "approved": (approvals or {}).get(one["asset"]) == "approved"})
    # A carousel is ready only when every slide has its picture; a slide that failed fails the whole request.
    ready_count = len(pictures)
    if state == "ready" and slides and len(pictures) < total:
        pictures = []
        failed_slide = any(state_of(one.get("status") or "") == "failed" for one in slides)
        state = "failed" if failed_slide else "working"
        if failed_slide:
            job = {**job, "error": next((one.get("error") for one in slides if state_of(one.get("status") or "") == "failed"), "")}
    if state == "ready" and not pictures:
        state = "working"
    error = ""
    reason = ""
    if state == "failed":
        reason = why_failed(job)
        message = " ".join(str(job.get("error") or "").split())[:200]
        safe = message and "http" not in message.lower() and "token" not in message.lower() and "key" not in message.lower()
        error = PROBLEM_TEXT[reason] if reason in ("budget", "quality") else (message if safe else GENERIC_PROBLEM)
    return {"job_id": job_id, "kind": kind, "state": state, "pictures": pictures,
            "needs_approval": any(not p["approved"] for p in pictures),
            "notes": clean_notes(job.get("quality_notes")), "error": error, "reason": reason, "can_retry": state == "failed",
            "slides_total": total if slides else 0, "slides_ready": ready_count if slides else 0,
            "quality": str(job.get("quality_status") or "")[:40]}
