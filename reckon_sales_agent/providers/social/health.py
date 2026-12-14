"""Health of a connected account, from facts the caller already has (pure).

``status`` is one of the labels below; ``message`` is plain language for the Channels page.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

HEALTHY, EXPIRING, EXPIRED, RECONNECT, REVIEW, LIMITED, ERROR = (
    "Healthy", "Expiring soon", "Expired", "Needs reconnect", "Needs app review", "Rate limited", "Problem")
EXPIRY_WARNING_DAYS = 7


@dataclass(frozen=True)
class Health:
    status: str
    message: str

    @property
    def ok(self) -> bool:
        return self.status in (HEALTHY, EXPIRING)


def assess(platform: str, token_expires_on: date | None, today: date, last_error_kind: str = "",
           publish_capability: str = "api") -> Health:
    if token_expires_on and token_expires_on < today:
        return Health(EXPIRED, f"The {platform} connection has ended. Reconnect it on the Channels page.")
    if last_error_kind == "reconnect":
        return Health(RECONNECT, f"{platform} no longer lets us in. Reconnect it on the Channels page.")
    if last_error_kind in ("review", "paid", "permission"):
        return Health(REVIEW, f"{platform} has not opened this feature to the app yet; posts are made by hand.")
    if last_error_kind in ("rate", "quota"):
        return Health(LIMITED, f"{platform} is limiting us for now; we will retry automatically.")
    if last_error_kind:
        return Health(ERROR, f"The last check of {platform} failed. We will check again.")
    if token_expires_on and (token_expires_on - today).days <= EXPIRY_WARNING_DAYS:
        return Health(EXPIRING, f"The {platform} connection ends in {(token_expires_on - today).days} days.")
    if publish_capability != "api":
        return Health(HEALTHY, f"Connected. {platform} posts are made by hand until the platform approves the app.")
    return Health(HEALTHY, f"{platform} is connected and working.")
