"""What an erasure request removes from a prospect, and which retention cases are due (pure)."""

from __future__ import annotations

from datetime import date, timedelta

from reckon_sales_agent.dataprotection.policy import Policy

PERSONAL_FIELDS = ("contact_name", "email", "phone", "normalized_phone", "social_profiles", "review_notes",
                   "identity_notes", "sources_seen", "consent_source", "optin_token", "email_check_note")
FULL_FIELDS = ("business_name", "normalized_name", "website", "domain", "address", "source_url", "external_id", "tags")
ERASED_NAME = "Erased record"


def plan_erasure(prospect: dict, *, full: bool = False) -> tuple[dict, list[tuple[str, str]]]:
    """Returns (field updates, [(suppression type, value)]).

    ``full`` also removes the business identity (use when the business is a person). The values that identified the
    person are returned so the caller can keep only their hash on the do-not-contact list.
    """
    suppress: list[tuple[str, str]] = []
    if prospect.get("email"):
        suppress.append(("Email", str(prospect["email"])))
    if prospect.get("phone"):
        suppress.append(("Phone", str(prospect["phone"])))
    if full and (prospect.get("domain") or prospect.get("website")):
        suppress.append(("Domain", str(prospect.get("domain") or prospect.get("website"))))
    updates: dict = {f: "" for f in PERSONAL_FIELDS}
    updates.update({"provenance_json": "{}", "do_not_contact": 1, "review_status": "Rejected",
                    "sms_consent": 0, "whatsapp_consent": 0, "retention_until": None})
    if full:
        updates.update({f: "" for f in FULL_FIELDS})
        updates["business_name"] = ERASED_NAME
    return updates, suppress


def due_for_retention(rows: list[dict], policy: Policy, today: date) -> list[str]:
    """Names of prospects whose last activity is older than the policy keeps them. Rows need name, review_status,
    modified (date or datetime) and do_not_contact; erased rows are left alone."""
    due = []
    for row in rows:
        if row.get("business_name") == ERASED_NAME:
            continue
        stamp = row.get("modified")
        stamp = stamp.date() if hasattr(stamp, "date") else stamp
        if not stamp:
            continue
        if stamp + timedelta(days=policy.retention_for(row.get("review_status"))) < today:
            due.append(row["name"])
    return due
