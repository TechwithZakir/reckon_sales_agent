"""Plain-language wording for lead-source and AI setup problems (pure: no Frappe imports).

Business users read these on Find customers. They say what is wrong and who can fix it, and never contain a key,
a token or a signed URL (only fixed sentences are returned, never the provider's own text).
"""

from __future__ import annotations

NEEDS_SEARCH_KEY = ("No search key is set up yet, so finding customers will not work. "
                    "Ask your platform administrator to add one in Sales Agent Platform Settings.")
SOURCE_OFF = ("This lead source is switched off. Ask your platform administrator to switch it on "
              "in Sales Agent Platform Settings.")
SOURCE_REJECTED = ("The search service did not accept its key. Ask your platform administrator to check it "
                   "in Sales Agent Platform Settings.")
SOURCE_BUDGET = "The monthly search allowance is used up. Ask your platform administrator to raise it."


def plain_discovery_failure(code: str | None, detail: str | None) -> str:
    """A sentence for a failed discovery job, or the empty string when the cause is not a setup problem."""
    text = (detail or "").lower()
    if "no brave search api key" in text or ("api key" in text and "no " in text and "configured" in text):
        return NEEDS_SEARCH_KEY
    if "disabled by the platform vendor" in text or "no lead source is switched on" in text:
        return SOURCE_OFF
    if code == "provider_budget" or "budget" in text and "reached" in text:
        return SOURCE_BUDGET
    if code in ("auth", "billing") or "did not accept" in text:
        return SOURCE_REJECTED
    return ""


def smart_sources_problem(errors: list[str | None]) -> str:
    """Why Smart Sources cannot run: ``errors`` holds one entry per switched-on source, None when that source is fine."""
    if not errors:
        return SOURCE_OFF
    if any(e is None for e in errors):
        return ""
    return plain_discovery_failure("not_permitted", " ".join(str(e) for e in errors)) or SOURCE_OFF


def ai_badge(*, enabled: bool, usable: bool, blocked_reason: str | None) -> dict:
    """What the AI badge on Find customers says: {state: on|rejected|off, label}. ``usable`` means a working key is set."""
    if not enabled:
        return {"state": "off", "label": ""}
    if blocked_reason:
        return {"state": "rejected", "label": "AI key not accepted"}
    if not usable:
        return {"state": "off", "label": "AI needs a key"}
    return {"state": "on", "label": "AI assist on"}
