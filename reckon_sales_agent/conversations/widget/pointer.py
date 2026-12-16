"""State of the old "Website chat" Integrations card, taken from the new Conversations widget (pure, no Frappe).

The card is now a pointer to Chat and channels. It is "on" when at least one enabled Website inbox has an allowed
website, "warn" when inboxes are enabled but none has an allowed website, and "off" otherwise.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

ON, WARN, OFF = "on", "warn", "off"


def pointer_state(inboxes: Iterable[Mapping]) -> dict:
    """``inboxes``: one mapping per Website inbox of the Company with ``enabled`` and ``origins`` (the allowed-websites text)."""
    enabled = [i for i in inboxes if i.get("enabled")]
    ready = [i for i in enabled if any(line.strip() for line in str(i.get("origins") or "").splitlines())]
    if ready:
        return {"state": ON, "count": len(ready), "enabled": len(enabled)}
    if enabled:
        return {"state": WARN, "count": 0, "enabled": len(enabled)}
    return {"state": OFF, "count": 0, "enabled": 0}
