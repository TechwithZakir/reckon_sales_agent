"""Arithmetic for the limits panel (pure: no Frappe imports)."""

from __future__ import annotations

import math


def eta_minutes(waiting: int, finished_in_window: int, window_minutes: int = 20) -> int | None:
    """Minutes until the waiting work is done at the recent pace, or None when nothing finished lately."""
    if waiting <= 0:
        return 0
    if finished_in_window <= 0:
        return None
    return max(1, math.ceil(waiting / (finished_in_window / window_minutes)))


def plain_ai_pause(reason) -> str:
    """Say in plain words why the AI is paused. The provider's own text ("invalid x-api key") is for logs, not for people.

    Returns a template-free English sentence; the caller wraps it with the translation function.
    """
    text = str(reason or "").lower()
    if any(w in text for w in ("key", "auth", "permission", "unauthor", "401", "403")):
        return "The AI key is not valid. Ask your administrator to update it."
    if any(w in text for w in ("credit", "billing", "balance", "quota", "payment", "402")):
        return "The AI account has no credit left. Ask your administrator to top it up."
    return "The AI provider reported a problem. The agents use simple rules until it is fixed."
