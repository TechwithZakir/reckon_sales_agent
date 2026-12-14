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


def view(job_id: str, kind: str, job: dict, slides: list[dict] | None = None, approvals: dict | None = None) -> dict:
    """What the composer shows for one request. ``job`` is the Media Studio job view; ``slides`` the carousel's slide views."""
    state = state_of(job.get("status") or "")
    pictures: list[dict] = []
    if state == "ready":
        for one in (slides or [job]):
            if one.get("asset") and one.get("revision"):
                pictures.append({"asset": one["asset"], "revision": int(one["revision"]), "kind": "image",
                                 "approved": (approvals or {}).get(one["asset"]) == "approved"})
    if state == "ready" and not pictures:
        state = "working"
    error = ""
    if state == "failed":
        message = " ".join(str(job.get("error") or "").split())[:200]
        error = message if message and "http" not in message.lower() and "token" not in message.lower() else GENERIC_PROBLEM
    return {"job_id": job_id, "kind": kind, "state": state, "pictures": pictures,
            "needs_approval": any(not p["approved"] for p in pictures),
            "notes": clean_notes(job.get("quality_notes")), "error": error,
            "quality": str(job.get("quality_status") or "")[:40]}
