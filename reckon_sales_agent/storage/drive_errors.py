"""Drive failure classification and retry policy (RSA-608). Pure: duck-types Google errors, imports no SDK.

Each failure maps to a typed error with a plain-language message and a recovery state. ``detail`` is scrubbed
of tokens and signed URLs before it is stored or logged.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import TypeVar

from reckon_sales_agent.contracts.errors import (
    ProviderUnavailable,
    SalesAgentError,
    StorageNotConnected,
    StorageUploadFailed,
    Timeout,
    ValidationFailed,
)

T = TypeVar("T")

# Recovery states shown to the user and stored on the connection or job.
RECONNECT, REPICK_FOLDER, WAIT_RETRY, FREE_SPACE, FIX_FILE = "reconnect", "choose_folder", "retry_later", "free_space", "fix_file"

_SECRET = re.compile(r"(\bsk-[\w\-]{16,}|\bAIza[\w\-]{20,}|\bGOCSPX-[\w\-]{12,}|ya29\.[\w\-.]+|1//[\w\-.]+|(?:access_token|refresh_token|client_secret|code|state|key|signature|"
                     r"X-Goog-Signature|token)=[^&\s\"']+|Bearer\s+[\w\-.~+/=]+|https?://\S*[?&](?:token|sig|signature)=\S*)",
                     re.I)

MESSAGES = {
    RECONNECT: "Google Drive needs to be connected again. Open the Drive settings and choose Reconnect.",
    REPICK_FOLDER: "The Drive folder cannot be found any more. Choose a folder again in the Drive settings.",
    WAIT_RETRY: "Google Drive is busy or unreachable. We will try again shortly.",
    FREE_SPACE: "Your Google Drive is full. Free up space or choose another folder, then try again.",
    FIX_FILE: "This file could not be saved to Google Drive. Check the file and try again.",
}


def scrub(text: object, limit: int = 300) -> str:
    """Remove token-like strings and signed URL parameters from text meant for logs or records."""
    return _SECRET.sub("[hidden]", str(text or ""))[:limit]


def _status(exc: BaseException) -> int:
    resp = getattr(exc, "resp", None)
    for value in (getattr(resp, "status", None), getattr(exc, "status_code", None), getattr(exc, "status", None)):
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return 0


def _reason(exc: BaseException) -> str:
    content = getattr(exc, "content", b"")
    if isinstance(content, bytes):
        content = content.decode("utf-8", "ignore")
    return f"{content} {exc}".lower()


def classify(exc: BaseException) -> SalesAgentError:
    """Typed, plain-language error for any failure raised while talking to Drive."""
    if isinstance(exc, SalesAgentError):
        return exc
    status, reason, name = _status(exc), _reason(exc), type(exc).__name__
    detail = scrub(f"{name} {status} {reason}")
    if name == "RefreshError" or "invalid_grant" in reason or status == 401 or "invalid credentials" in reason:
        return StorageNotConnected(MESSAGES[RECONNECT], detail, code=RECONNECT)
    if status == 404:
        return StorageUploadFailed(MESSAGES[REPICK_FOLDER], detail, code=REPICK_FOLDER)
    if status == 403 and ("storagequotaexceeded" in reason or "quota" in reason and "storage" in reason):
        return ValidationFailed(MESSAGES[FREE_SPACE], detail, code=FREE_SPACE)
    if status in (403, 429) and any(k in reason for k in ("ratelimit", "rate limit", "userratelimit", "quota")) or status == 429:
        return ProviderUnavailable(MESSAGES[WAIT_RETRY], detail, code=WAIT_RETRY)
    if status == 403:
        return StorageNotConnected(MESSAGES[RECONNECT], detail, code=RECONNECT)
    if status >= 500 or isinstance(exc, ConnectionError):
        return StorageUploadFailed(MESSAGES[WAIT_RETRY], detail, code=WAIT_RETRY)
    if isinstance(exc, TimeoutError) or "timed out" in reason:
        return Timeout(MESSAGES[WAIT_RETRY], detail, code=WAIT_RETRY)
    return StorageUploadFailed(MESSAGES[FIX_FILE], detail, code=FIX_FILE)


def is_retryable(err: SalesAgentError) -> bool:
    return err.code == WAIT_RETRY


def backoff_delays(attempts: int = 4, base: float = 1.0, cap: float = 30.0) -> list[float]:
    return [min(cap, base * 2 ** i) for i in range(max(0, attempts - 1))]


def with_retry(fn: Callable[[], T], attempts: int = 4, sleep: Callable[[float], None] = time.sleep) -> T:
    """Run ``fn``; retry only transient failures with bounded exponential backoff. Others raise at once, typed."""
    delays = backoff_delays(attempts)
    for index in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - classified below
            err = classify(exc)
            if not is_retryable(err) or index >= len(delays):
                raise err from None
            sleep(delays[index])
    raise StorageUploadFailed(MESSAGES[WAIT_RETRY], code=WAIT_RETRY)  # pragma: no cover
