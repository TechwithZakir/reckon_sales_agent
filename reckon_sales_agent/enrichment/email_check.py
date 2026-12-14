"""Email deliverability class without sending anything (pure; the MX lookup is injected)."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from reckon_sales_agent.discovery.normalize import FREE_MAIL, ROLE_LOCALS

DISPOSABLE_DOMAINS = frozenset({
    "mailinator.com", "guerrillamail.com", "guerrillamail.net", "10minutemail.com", "tempmail.com", "temp-mail.org",
    "throwawaymail.com", "yopmail.com", "trashmail.com", "sharklasers.com", "getnada.com", "maildrop.cc",
    "dispostable.com", "fakeinbox.com", "mailnesia.com", "mintemail.com", "moakt.com", "emailondeck.com",
})
EXTRA_ROLE_LOCALS = {"sales", "info", "admin", "noreply", "no-reply", "postmaster", "webmaster", "careers", "press",
                     "team", "enquiries", "orders"}
SYNTAX = re.compile(r"^[a-z0-9._%+\-]{1,64}@([a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")

# classes
DELIVERABLE, RISKY, UNDELIVERABLE, UNKNOWN = "deliverable", "risky", "undeliverable", "unknown"

# An MX resolver takes a domain and returns the MX hosts; raise LookupError for NXDOMAIN, TimeoutError if unsure.
MxResolver = Callable[[str], list[str]]


@dataclass(frozen=True)
class EmailCheck:
    email: str
    syntax_ok: bool
    mx: str  # "ok" | "none" | "unknown" | "skipped"
    is_role: bool
    is_disposable: bool
    is_free: bool
    deliverability: str
    reasons: tuple[str, ...]

    @property
    def verified_status(self) -> str:
        """Maps to FieldValue.verified."""
        return {DELIVERABLE: "verified", RISKY: "unverified", UNKNOWN: "unverified",
                UNDELIVERABLE: "failed"}[self.deliverability]


def is_role_address(local: str) -> bool:
    base = local.lower().split("+")[0]
    return base in ROLE_LOCALS or base in EXTRA_ROLE_LOCALS


def check_email(email: str, resolver: MxResolver | None = None) -> EmailCheck:
    value = (email or "").strip().lower()
    if not SYNTAX.match(value) or ".." in value:
        return EmailCheck(value, False, "skipped", False, False, False, UNDELIVERABLE, ("Not a valid address.",))
    local, _, domain = value.partition("@")
    role, free = is_role_address(local), domain in FREE_MAIL
    disposable = domain in DISPOSABLE_DOMAINS or any(domain.endswith("." + d) for d in DISPOSABLE_DOMAINS)
    reasons: list[str] = []
    mx = "skipped"
    if resolver is not None:
        try:
            hosts = [h for h in resolver(domain) if h and h != "."]  # a "." host is a null MX (RFC 7505)
            mx = "ok" if hosts else "none"
        except LookupError:
            mx = "none"
        except (TimeoutError, OSError):
            mx = "unknown"
    if mx == "none":
        return EmailCheck(value, True, mx, role, disposable, free, UNDELIVERABLE,
                          ("The domain has no mail server.",))
    if disposable:
        return EmailCheck(value, True, mx, role, True, free, UNDELIVERABLE, ("Disposable mailbox service.",))
    if role:
        reasons.append("Shared role address (info@, sales@ ...): reaches a team, not a person.")
    if free:
        reasons.append("Free mailbox, not a company address.")
    if mx == "unknown":
        reasons.append("Mail server lookup did not answer.")
        return EmailCheck(value, True, mx, role, False, free, UNKNOWN, tuple(reasons))
    if mx == "skipped":
        reasons.append("Mail server not checked.")
        return EmailCheck(value, True, mx, role, False, free, UNKNOWN, tuple(reasons))
    return EmailCheck(value, True, mx, role, False, free, RISKY if (role or free) else DELIVERABLE, tuple(reasons))
