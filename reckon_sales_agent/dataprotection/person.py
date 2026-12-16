"""Pure helpers for erasing one person's data (no database): what identifies them, what is removed from campaign
members and research, the fixed reason list, and the typed confirmation. Nothing here returns personal values."""

from __future__ import annotations

from reckon_sales_agent.discovery.normalize import normalize_email, normalize_phone

CONFIRM_WORD = "ERASE"

# Fixed reasons so no free text (which could hold a name) reaches the log or the do-not-contact list.
REASONS = {
    "requested": "The person asked us to delete their data",
    "wrong_person": "We kept the details by mistake",
    "other": "Other",
}

MEMBER_UPDATES = {"email": "", "phone": "", "unsubscribe_token": "", "idempotency_key": "", "source_name": "",
                  "eligibility_reason": "", "reply_classification": "", "last_event": "", "next_action_on": None,
                  "status": "Stopped", "stop_reason": "Data erased"}
REPORT_TEXT_FIELDS = ("summary", "recommended_offer", "pages_reviewed", "unknowns", "error")


def clean_reason(code: str | None) -> str:
    code = str(code or "").strip().lower()
    return code if code in REASONS else "requested"


def identifiers(prospect: str | None = None, email: str | None = None, phone: str | None = None) -> dict:
    """The normalised lookup values. Raises ValueError when nothing usable is given."""
    out = {"prospect": str(prospect or "").strip(), "email": normalize_email(email),
           "phone": normalize_phone(phone) if str(phone or "").strip() else ""}
    if not (out["prospect"] or out["email"] or out["phone"]):
        raise ValueError("Give an email address, a phone number or a prospect ID.")
    return out


def confirmed(text: str | None) -> bool:
    return str(text or "").strip().upper() == CONFIRM_WORD


def summarise(prospects, members, reports, crm_linked) -> dict:
    """Counts only, plus whether anything was found."""
    counts = {"prospects": len(set(prospects)), "campaign_members": len(set(members)),
              "research_notes": len(set(reports)), "in_crm": len(set(crm_linked))}
    counts["found"] = any(counts[k] for k in ("prospects", "campaign_members", "research_notes"))
    return counts
