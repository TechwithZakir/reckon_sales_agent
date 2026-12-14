"""Image provider interface (pure: no SDK, no Frappe). SDKs live only inside the adapter files."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from reckon_sales_agent.contracts.providers import CostEstimate

# Longest side and the aspect ratios the Media Studio offers (contracts/media.py).
ASPECT_RATIOS = ("1:1", "4:5", "9:16", "16:9", "1.91:1")
MAX_REFERENCES = 4
MAX_REFERENCE_BYTES = 8 * 1024 * 1024
MAX_PROMPT_CHARS = 4000


@dataclass(frozen=True)
class ImageUsage:
    """What the provider says it used. Counts only; never the prompt or the picture."""
    images: int = 1
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class ImageResult:
    data: bytes
    mime_type: str
    usage: ImageUsage
    provider: str
    model: str


class ImageProvider(Protocol):
    provider: str
    model: str

    def generate(self, prompt: str, aspect_ratio: str, reference_bytes: list[bytes]) -> ImageResult:
        """One image. Raises ProviderUnavailable (429/5xx/timeout), ProviderRejected (policy/bad request)."""

    def estimate_cost(self, aspect_ratio: str, reference_count: int = 0) -> CostEstimate: ...


def check_inputs(prompt: str, aspect_ratio: str, reference_bytes: list[bytes]) -> None:
    """Shared input checks, run by every adapter before a paid call."""
    from reckon_sales_agent.contracts.errors import ValidationFailed

    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
        raise ValidationFailed("The image description is empty or too long.", "prompt length")
    if aspect_ratio not in ASPECT_RATIOS:
        raise ValidationFailed("That image shape is not available.", f"aspect {aspect_ratio!r}")
    if len(reference_bytes) > MAX_REFERENCES:
        raise ValidationFailed(f"Use at most {MAX_REFERENCES} reference images.", "too many references")
    if any(len(blob) > MAX_REFERENCE_BYTES for blob in reference_bytes):
        raise ValidationFailed("A reference image is too large.", "reference too large")


def sniff_mime(blob: bytes) -> str:
    """image/png, image/jpeg or image/webp from the first bytes (reference pictures come from the customer's Drive, so
    they are often JPEG; labelling them PNG can make a provider refuse the file). Unknown content is sent as PNG."""
    if blob[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


def sniff_extension(blob: bytes) -> str:
    return _EXT[sniff_mime(blob)]


def status_error(status: int | None, detail: str = ""):
    """Map an HTTP status to the typed error: 408/429/5xx retryable, 401/403 is a setup problem, other 4xx rejected."""
    from reckon_sales_agent.contracts.errors import ProviderRejected, ProviderUnavailable, Timeout

    if status == 408:
        return Timeout("The image service took too long. Try again shortly.", detail)
    if status == 429 or (status is not None and status >= 500):
        return ProviderUnavailable("The image service is busy right now. Try again in a few minutes.", detail)
    if status in (401, 403):
        return ProviderRejected("The image service did not accept the key. Ask your administrator to check it.",
                                detail, code="provider_auth")
    return ProviderRejected("The image service could not create that picture. Change the description and try again.",
                            detail)


def translate_sdk_error(exc: Exception):
    """Typed error from any SDK exception, by duck typing (status_code / code / class name), so no SDK import is needed.

    The detail holds the class name and status only: SDK messages can echo parts of the key or the prompt.
    """
    from reckon_sales_agent.contracts.errors import ProviderUnavailable, SalesAgentError, Timeout

    if isinstance(exc, SalesAgentError):
        return exc
    name = type(exc).__name__
    status = getattr(exc, "status_code", None)
    if not isinstance(status, int):
        status = getattr(exc, "code", None)
    status = status if isinstance(status, int) else None
    detail = f"{name} status={status}"
    low = name.lower()
    if "timeout" in low or isinstance(exc, TimeoutError):
        return Timeout("The image service took too long. Try again shortly.", detail)
    if status is None and any(word in low for word in ("connection", "connect", "network", "protocol")):
        return ProviderUnavailable("The image service could not be reached. Try again shortly.", detail)
    if status is None:
        return status_error(None, detail)
    return status_error(status, detail)
