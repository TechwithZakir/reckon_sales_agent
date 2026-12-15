"""Human check for the website chat (Cloudflare Turnstile), behind a small seam. Owner: CA3.

Business code asks ``verify(secret, response)`` and gets a yes or no. The only network call is one POST to Cloudflare's
fixed ``siteverify`` address. The secret and the visitor's answer are never logged or returned, and any problem (timeout,
bad answer, Cloudflare unreachable) counts as "not verified": the check fails closed, the visitor may try again.
Tests install a fake with ``set_verifier``.
"""

from __future__ import annotations

import re
from typing import Protocol

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TIMEOUT_SECONDS = 8
_ANSWER = re.compile(r"^[\x21-\x7e]{1,2048}$")  # what the Turnstile script produces: printable, no spaces
SITE_KEY = re.compile(r"^[0-9A-Za-z_\-]{8,80}$")
SECRET_KEY = re.compile(r"^[\x21-\x7e]{8,200}$")


class CaptchaVerifier(Protocol):
    def verify(self, secret: str, response: str) -> bool: ...


class TurnstileVerifier:
    def verify(self, secret: str, response: str) -> bool:
        if not secret or not isinstance(response, str) or not _ANSWER.match(response):
            return False
        try:
            import requests

            reply = requests.post(SITEVERIFY_URL, data={"secret": secret, "response": response},
                                  timeout=TIMEOUT_SECONDS, allow_redirects=False)
            if reply.status_code != 200:
                return False
            return reply.json().get("success") is True
        except Exception:  # noqa: BLE001 - a network or parse problem is "not verified", and says nothing about the secret
            return False


_verifier: CaptchaVerifier | None = None


def set_verifier(verifier: CaptchaVerifier | None) -> None:
    global _verifier
    _verifier = verifier


def get_verifier() -> CaptchaVerifier:
    return _verifier if _verifier is not None else TurnstileVerifier()
