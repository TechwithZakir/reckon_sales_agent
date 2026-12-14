"""The score explanation drawer and the "approved but not in the CRM" reasons (pure)."""

from __future__ import annotations

SCORE_PARTS = (
    ("industry_fit", "Industry match"), ("operational_complexity", "How complex the business is"),
    ("need_signal", "Signs of a need"), ("scale", "Size of the business"), ("evidence_quality", "Quality of the evidence"),
)


def _score(value):
    return None if value in (None, "") else round(float(value), 1)


def _lines(text) -> list[str]:
    return [line.strip() for line in str(text or "").replace("\r", "").split("\n") if line.strip()]


def _sentences(text) -> list[str]:
    parts = [p.strip() for p in str(text or "").replace("\n", " ").split(". ") if p.strip()]
    return [p if p.endswith(".") else p + "." for p in parts]


def drawer(prospect: dict, qualification: dict | None) -> dict:
    """What the drawer shows: the scores, why, what is unknown, and where the evidence is."""
    q = qualification or {}
    result = q.get("override_result") or q.get("result") or prospect.get("qualification_status") or ""
    return {
        "result": result,
        "overridden": bool(q.get("override_result")),
        "override_reason": q.get("override_reason") or "",
        "scores": {
            "fit": _score(q.get("fit_score", prospect.get("fit_score"))),
            "ai_fit": _score(q.get("ai_fit_score", prospect.get("ai_fit_score"))),
            "buying_signal": _score(q.get("buying_signal_score", prospect.get("buying_signal_score"))),
            "evidence": _score(q.get("evidence_confidence", prospect.get("evidence_confidence"))),
            "deal_probability": _score(q.get("deal_probability", prospect.get("deal_probability"))),
        },
        "contactability": q.get("contactability") or prospect.get("contactability") or "",
        "parts": [{"key": key, "label": label, "value": _score(q.get(key))} for key, label in SCORE_PARTS
                  if q.get(key) not in (None, "")],
        "why": _sentences(q.get("explanation")),
        "unknowns": _lines(q.get("unknowns")),
        "ai_reasoning": q.get("ai_rationale") or "",
        "ai_risks": _lines(q.get("ai_risks")),
        "has_score": bool(q),
    }


def not_in_crm_reason(row: dict, syncable: dict) -> dict:
    """Why an Approved prospect has no CRM lead yet, and what to do (``code`` is stable, ``text`` is plain language)."""
    if row.get("merged_into"):
        return {"code": "merged", "text": "This record was merged into another lead.", "action": "none"}
    if not syncable.get("business_name"):
        return {"code": "name_restricted", "action": "research",
                "text": "The source only allows the business name to be kept for a short time. Research the website; "
                        "once it confirms the name, the lead can go to the CRM."}
    if row.get("email") and not syncable.get("email") or row.get("phone") and not syncable.get("phone"):
        return {"code": "contact_restricted", "action": "sync",
                "text": "Some contact details come from a source that does not allow keeping them. Try the CRM sync; "
                        "it copies only what is allowed."}
    return {"code": "not_synced", "action": "sync",
            "text": "Approved, but the CRM copy has not been made yet. Try again."}
