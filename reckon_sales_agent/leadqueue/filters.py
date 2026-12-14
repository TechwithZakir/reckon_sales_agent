"""Review queue filters, sorting and paging (pure: no Frappe imports, unit-tested).

``clean`` turns whatever the browser sent into a small, validated filter dict (unknown keys are dropped, odd values are
ignored, never raised). ``frappe_filters`` turns that into ``frappe.get_list`` filters; the phone and email *check*
results are computed from the data, so they are applied in Python (``apply_checks``) on a bounded set of rows.
"""

from __future__ import annotations

PAGE_SIZE = 50
WIDE_CAP = 3000          # rows looked at when a computed filter (phone/email check) is on
MAX_PAGE = 2000
REVIEW_STATUSES = ("Pending", "Deferred", "Approved", "Rejected")
QUALIFICATIONS = ("Qualified", "Needs Review", "Not Qualified")
EMAIL_STATUSES = ("Company address", "Role address", "Role address (company)", "Free mailbox", "Other domain", "Invalid")
PHONE_STATUSES = ("Mobile", "Landline", "Valid", "Check number")

# Whitelisted ORDER BY strings: the browser only ever sends the key.
SORTS = {
    "best": "deal_probability desc, fit_score desc, creation desc",
    "newest": "creation desc",
    "oldest": "creation asc",
    "fit": "fit_score desc, creation desc",
    "buying": "buying_signal_score desc, creation desc",
    "evidence": "evidence_confidence desc, creation desc",
    "identity": "identity_confidence desc, creation desc",
    "name": "business_name asc",
    "city": "city asc, business_name asc",
}
DEFAULT_SORT = "best"
DEFAULT_FILTERS = {"review_status": "Pending"}


def _text(value, limit: int = 80) -> str:
    text = " ".join(str(value or "").split())
    return text.replace("%", "").replace("_", " ")[:limit].strip()


def _num(value, low: float = 0, high: float = 100):
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return max(low, min(high, number))


def _yes_no(value) -> str:
    value = str(value or "").lower()
    return value if value in ("yes", "no") else ""


def clean(raw) -> dict:
    """A validated filter dict (only keys that carry a value)."""
    raw = raw if isinstance(raw, dict) else {}
    out: dict = {}
    status = raw.get("review_status", DEFAULT_FILTERS["review_status"])
    if status in REVIEW_STATUSES:
        out["review_status"] = status          # "" or anything else means all statuses
    if raw.get("qualification") in QUALIFICATIONS + ("Not scored",):
        out["qualification"] = raw["qualification"]
    for key in ("source_type", "city", "industry", "q"):
        value = _text(raw.get(key), 60 if key != "q" else 80)
        if value:
            out[key] = value
    for key in ("campaign", "discovery_campaign"):
        value = str(raw.get(key) or "").strip()[:140]
        if value:
            out[key] = value
    for key in ("score_min", "score_max", "identity_min"):
        value = _num(raw.get(key))
        if value is not None:
            out[key] = value
    for key in ("has_email", "has_phone", "duplicate"):
        value = _yes_no(raw.get(key))
        if value:
            out[key] = value
    if raw.get("email_status") in EMAIL_STATUSES:
        out["email_status"] = raw["email_status"]
    if raw.get("phone_status") in PHONE_STATUSES:
        out["phone_status"] = raw["phone_status"]
    if "score_min" in out and "score_max" in out and out["score_min"] > out["score_max"]:
        out["score_min"], out["score_max"] = out["score_max"], out["score_min"]
    return out


def sort_key(value) -> str:
    return value if value in SORTS else DEFAULT_SORT


def page_number(value) -> int:
    try:
        return max(1, min(MAX_PAGE, int(value)))
    except (TypeError, ValueError):
        return 1


def needs_wide(flt: dict) -> bool:
    """Computed filters (the phone / email check) cannot be done by the database."""
    return bool(flt.get("email_status") or flt.get("phone_status"))


def frappe_filters(flt: dict, company: str, campaign_members: list[str] | None = None) -> list[list]:
    """``frappe.get_list`` filters. The Company is always the first one, taken from the server."""
    rows: list[list] = [["company", "=", company]]
    if flt.get("review_status"):
        rows.append(["review_status", "=", flt["review_status"]])
    rows.append(["merged_into", "is", "not set"])  # a merged duplicate is a record, not something to review
    qual = flt.get("qualification")
    if qual == "Not scored":
        rows.append(["qualification_status", "is", "not set"])
    elif qual:
        rows.append(["qualification_status", "=", qual])
    for key in ("source_type", "discovery_campaign"):
        if flt.get(key):
            rows.append([key, "=", flt[key]])
    for key in ("city", "industry"):
        if flt.get(key):
            rows.append([key, "like", f"%{flt[key]}%"])
    if flt.get("q"):
        rows.append(["business_name", "like", f"%{flt['q']}%"])
    if "score_min" in flt:
        rows.append(["fit_score", ">=", flt["score_min"]])
    if "score_max" in flt:
        rows.append(["fit_score", "<=", flt["score_max"]])
    if "identity_min" in flt:
        rows.append(["identity_confidence", ">=", flt["identity_min"]])
    for key, field in (("has_email", "email"), ("has_phone", "phone")):
        if flt.get(key):
            rows.append([field, "is", "set" if flt[key] == "yes" else "not set"])
    if flt.get("duplicate"):
        rows.append(["possible_duplicate_of", "is", "set" if flt["duplicate"] == "yes" else "not set"])
    if flt.get("campaign"):
        rows.append(["name", "in", list(campaign_members or []) or ["-"]])  # an empty campaign matches nothing
    return rows


def apply_checks(rows: list[dict], flt: dict, email_check, phone_check) -> list[dict]:
    """Keep rows whose computed email / phone check equals the filter; also stamps both checks on every row."""
    kept = []
    for row in rows:
        row["email_status"] = email_check(row)
        row["phone_status"] = phone_check(row)
        if flt.get("email_status") and row["email_status"] != flt["email_status"]:
            continue
        if flt.get("phone_status") and row["phone_status"] != flt["phone_status"]:
            continue
        kept.append(row)
    return kept


def window(total: int, page: int) -> tuple[int, int]:
    """(start, page) clamped so a page past the end falls back to the last page."""
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(page, pages)
    return (page - 1) * PAGE_SIZE, page
