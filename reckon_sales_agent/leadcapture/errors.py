"""One refusal type for the whole feature: an HTTP status, a machine code and a plain sentence."""

from __future__ import annotations


class CaptureError(Exception):
    def __init__(self, status: int, code: str, message: str, retry_after: int = 0):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = int(retry_after or 0)


INVALID_TOKEN = "Sign in again: this connection is no longer valid."


def invalid_token() -> CaptureError:
    """The single answer for a missing, malformed, unknown, wrong, expired, revoked or no-longer-allowed token."""
    return CaptureError(401, "invalid_token", INVALID_TOKEN)


def bad_request(message: str) -> CaptureError:
    return CaptureError(400, "bad_request", message)
