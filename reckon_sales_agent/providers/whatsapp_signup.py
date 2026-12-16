"""The one place that calls Meta's Graph API for WhatsApp Embedded Signup (fixed host graph.facebook.com). Owner: CA3. No Frappe import.

``MetaSignup`` takes a transport, so tests use a fake and no real call is ever made. Rules:
- the business token is sent in the ``Authorization`` header, never in the address;
- no error text from Meta or the HTTP library is passed on (it can hold tokens or addresses): a failure is a
  ``SignupError`` with a plain sentence, a ``kind`` and the Meta error code only;
- ``kind``: ``token`` (expired or invalid), ``permission``, ``limit``, ``bad_request``, ``network``, ``server``.

Endpoints are the ones in Meta's Embedded Signup documentation (code exchange, number registration with a two-step PIN,
WABA app subscription). Unverified from this checkout: see docs/conversation-agent/whatsapp-embedded-signup-research.md.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass

HOST = "https://graph.facebook.com"
VERSION = "v23.0"          # the one place the Graph version is set (supported by Meta until 2027-10-08; newer ones exist)
SIGNUP_EXTRAS = {"setup": {}}   # FB.login extras for Embedded Signup v4; nothing else is documented as required
_ID = re.compile(r"^\d{5,25}$")
_CODE = re.compile(r"^[A-Za-z0-9_\-\.~]{8,600}$")


class SignupError(Exception):
    def __init__(self, message: str, kind: str = "bad_request", code: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.kind, self.code, self.retryable = kind, code, retryable


@dataclass(frozen=True)
class TokenGrant:
    token: str
    expires_in: int | None = None            # seconds, when Meta says; None means "no expiry given"

    def __repr__(self) -> str:                # never show the token
        return f"TokenGrant(expires_in={self.expires_in})"


@dataclass(frozen=True)
class PhoneInfo:
    display_phone: str
    verified_name: str
    quality: str = ""


Transport = Callable[[str, str, dict], "tuple[int, dict]"]
"""``transport(method, url, options) -> (http_status, json_body)``; options: params, json, headers."""


def default_transport(method: str, url: str, options: dict) -> tuple[int, dict]:
    import requests

    if not url.startswith(HOST + "/"):
        raise SignupError("This address is not allowed.", kind="bad_request")
    try:
        response = requests.request(method, url, params=options.get("params"), json=options.get("json"),
                                    headers=options.get("headers"), timeout=30, allow_redirects=False)
    except requests.RequestException:
        raise SignupError("Meta could not be reached. Try again in a few minutes.", kind="network", retryable=True) from None
    try:
        body = response.json()
    except ValueError:
        body = {}
    return response.status_code, body if isinstance(body, dict) else {}


def valid_id(value: str) -> bool:
    return bool(_ID.match(value or ""))


def valid_code(value: str) -> bool:
    return bool(_CODE.match(value or ""))


def new_pin() -> str:
    """A six digit two-step PIN made on the server. It is stored encrypted and never shown."""
    return f"{secrets.randbelow(900000) + 100000}"


def explain(status: int, body: dict) -> SignupError:
    """A plain error from Meta's reply: only the numeric code is read, never the text."""
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    code = error.get("code") if isinstance(error.get("code"), int) else None
    if code == 133016:  # Meta allows 10 register / deregister calls per number per 72 hours
        return SignupError("This number was set up too many times in a short while. Try again in three days.", "limit", code)
    if status == 401 or code in (190, 0):
        return SignupError("Meta no longer accepts this connection. Connect WhatsApp again.", "token", code)
    if code in (10, 200, 299, 3) or status == 403:
        return SignupError("Meta did not allow this. Check that the WhatsApp number and account are yours and try again.",
                           "permission", code)
    if code in (4, 17, 32, 613, 80007, 130429) or status == 429:
        return SignupError("Meta asked us to slow down. Try again in a few minutes.", "limit", code, retryable=True)
    if status >= 500:
        return SignupError("Meta had a problem on its side. Try again in a few minutes.", "server", code, retryable=True)
    return SignupError("Meta did not accept the request. Finish the steps in Meta, then try again.", "bad_request", code)


class MetaSignup:
    def __init__(self, app_id: str, app_secret: str, transport: Transport | None = None, version: str = VERSION):
        if not (app_id and app_secret):
            raise SignupError("The system provider has not set up the Meta app yet.", "permission")
        self._app_id, self._secret = str(app_id), str(app_secret)
        self._send = transport or default_transport
        self._base = f"{HOST}/{version}"

    def _call(self, method: str, path: str, token: str | None = None, params: dict | None = None,
              json: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {token}"} if token else None
        status, body = self._send(method, f"{self._base}/{path}", {"params": params, "json": json, "headers": headers})
        if status >= 400 or (isinstance(body.get("error"), dict) and body["error"]):
            raise explain(status, body)
        return body

    def exchange_code(self, code: str) -> TokenGrant:
        """The one-time code from the signup becomes the customer's business token."""
        if not valid_code(code):
            raise SignupError("The sign-in code is missing. Start the WhatsApp connection again.", "bad_request")
        body = self._call("GET", "oauth/access_token", params={"client_id": self._app_id, "client_secret": self._secret,
                                                                 "code": code})
        token = body.get("access_token")
        if not isinstance(token, str) or not token:
            raise SignupError("Meta did not give a token. Try the WhatsApp connection again.", "bad_request")
        expires = body.get("expires_in")
        return TokenGrant(token, int(expires) if isinstance(expires, (int, float)) and expires > 0 else None)

    def phone_info(self, token: str, phone_number_id: str) -> PhoneInfo:
        self._check_id(phone_number_id)
        body = self._call("GET", phone_number_id, token, params={"fields": "display_phone_number,verified_name,quality_rating"})
        return PhoneInfo(str(body.get("display_phone_number") or "")[:40], str(body.get("verified_name") or "")[:140],
                         str(body.get("quality_rating") or "")[:20])

    def register(self, token: str, phone_number_id: str, pin: str) -> None:
        """Turn the number on for the Cloud API, with the two-step PIN we generated."""
        self._check_id(phone_number_id)
        if not re.fullmatch(r"\d{6}", pin or ""):
            raise SignupError("The two-step PIN is not valid.", "bad_request")
        self._call("POST", f"{phone_number_id}/register", token, json={"messaging_product": "whatsapp", "pin": pin})

    def subscribe(self, token: str, waba_id: str) -> None:
        """Our app receives this account's messages and status updates."""
        self._check_id(waba_id)
        self._call("POST", f"{waba_id}/subscribed_apps", token)

    def unsubscribe(self, token: str, waba_id: str) -> None:
        self._check_id(waba_id)
        self._call("DELETE", f"{waba_id}/subscribed_apps", token)

    @staticmethod
    def _check_id(value: str) -> None:
        if not valid_id(value):
            raise SignupError("Meta did not return the WhatsApp account and number. Finish the steps in Meta, then try again.",
                              "bad_request")
