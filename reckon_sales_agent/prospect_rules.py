"""Plain checks for a prospect typed in by hand (pure, no Frappe). Each returns a message to show, or "" when the value is fine.

The messages are English source text; the caller wraps them with the translation function.
"""

from __future__ import annotations

import re

NAME_LIMIT = 140
# javascript:, data:, mailto: and the like are not web addresses (host:port is fine).
_SCHEME = re.compile(r"^[a-z][a-z0-9+.\-]*:(?!//|\d)", re.I)

NAME_SIGNS = "Names cannot contain the signs < or >."
NAME_LONG = "A name can be up to {0} characters long. This one has {1}."
WEBSITE_SCHEME = "Website must be an http or https address."
EMAIL_BAD = "This email address does not look right. Check it, or leave it empty."


def check_name(text, label: str = "") -> str:
    """Names are saved as record titles: Frappe refuses < and >, and the column holds 140 characters."""
    value = str(text or "").strip()
    if re.search(r"[<>]", value):
        return NAME_SIGNS
    if len(value) > NAME_LIMIT:
        return NAME_LONG
    return ""


def check_website(text) -> str:
    value = str(text or "").strip()
    if not value:
        return ""
    if _SCHEME.match(value):
        return WEBSITE_SCHEME
    if "://" in value and not value.lower().startswith(("http://", "https://")):
        return WEBSITE_SCHEME
    return ""
