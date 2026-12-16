"""Token scopes and the roles that may use or manage the extension (pure)."""

from __future__ import annotations

SCOPE_CAPTURE = "capture:write"
SCOPE_LOOKUP = "lookup:read"
ALL_SCOPES = (SCOPE_CAPTURE, SCOPE_LOOKUP)
DEFAULT_SCOPES = ALL_SCOPES

# Function -> scopes of which at least one is needed. ``me`` accepts either.
FUNCTION_SCOPES = {
    "me": ALL_SCOPES,
    "lookup": (SCOPE_LOOKUP,),
    "resolve": (SCOPE_LOOKUP,),
    "lists": (SCOPE_LOOKUP,),
    "consent_wording": ALL_SCOPES,
    "capture": (SCOPE_CAPTURE,),
}

USER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})
MANAGER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser",
                           "System Manager"})


def parse_scopes(text) -> tuple[str, ...]:
    """Scopes from stored text; unknown names are dropped (a token can never gain a scope by editing text)."""
    if isinstance(text, (list, tuple, set)):
        parts = [str(p) for p in text]
    else:
        parts = str(text or "").replace(",", " ").split()
    return tuple(s for s in ALL_SCOPES if s in parts)


def join_scopes(scopes) -> str:
    return " ".join(parse_scopes(scopes))


def allows(scopes, function: str) -> bool:
    needed = FUNCTION_SCOPES.get(function)
    return bool(needed) and bool(set(parse_scopes(scopes)) & set(needed))


def may_use(roles) -> bool:
    return bool(set(roles or ()) & USER_ROLES)


def may_manage(roles) -> bool:
    return bool(set(roles or ()) & MANAGER_ROLES)
