"""Publishing channels: the fake used by the sandbox smoke test and an adapter over the existing social clients.

The adapter reuses ``agents.social.client_for`` (Facebook Page, LinkedIn): no new platform code. Instagram's API only
takes an image by public URL, and a public URL would mean keeping the picture outside the customer's Drive, which the
storage rule forbids, so Instagram is "post it by hand" until the owner decides otherwise (see the conformance note).
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Callable

from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.media.publishing.ports import PublishRequest, PublishResult
from reckon_sales_agent.storage.drive_errors import scrub

_IDS = itertools.count(1)
_URL = re.compile(r"https?://\S+")


class FakeChannel:
    """Never talks to anyone. Records what it would have posted. ``failures`` is consumed one per call."""

    needs_bytes = True

    def __init__(self, failures: list[Exception] | None = None):
        self.failures = list(failures or [])
        self.posts: list[PublishRequest] = []

    def publish(self, request: PublishRequest) -> PublishResult:
        if self.failures:
            raise self.failures.pop(0)
        self.posts.append(request)
        number = next(_IDS)
        return PublishResult(f"fake-{number:06d}", f"https://example.invalid/fake-post/{number}")


class SocialClientChannel:
    """A Facebook Page or LinkedIn organisation through the existing official-API client (agents/social.py)."""

    def __init__(self, platform: str, client, sleep: Callable[[float], None] | None = None):
        self.platform, self.client = platform, client
        self.needs_bytes = platform in ("LinkedIn", "Facebook Page")

    def publish(self, request: PublishRequest) -> PublishResult:
        from reckon_sales_agent.agents.social import SocialError

        if self.platform == "Instagram":
            raise ValidationFailed("Instagram only takes a picture from a public web address, which would take it out "
                                   "of your Google Drive. Please post it on Instagram by hand.", "instagram needs url",
                                   code="publish_manual")
        if not request.media:
            raise ValidationFailed("The picture could not be read.", "no bytes")
        try:
            if self.platform == "LinkedIn":
                result = self.client.publish(request.caption, link=request.link or None, image_bytes=request.media,
                                             alt_text=request.alt_text or None)
            else:
                result = self._facebook(request)
        except SocialError as exc:
            raw = str(exc)
            secret = str(getattr(self.client, "token", "") or "")
            if secret:
                raw = raw.replace(secret, "[hidden]")                     # a platform may echo the token back
            message = scrub(_URL.sub("[link]", raw), 200)
            raise ProviderRejected(f"The channel did not accept the post: {message}", "social error") from None
        except Exception as exc:  # noqa: BLE001 - classified by name; the message may hold a URL or token
            name = type(exc).__name__
            if "Timeout" in name:
                raise Timeout("The channel took too long to answer.", name) from None
            raise ProviderUnavailable("The channel could not be reached. We will try again.", name) from None
        return PublishResult(str(result["id"]), str(result.get("url") or ""))

    def _facebook(self, request: PublishRequest) -> dict:
        """Facebook accepts the picture as an upload (``source``), so no public URL is needed."""
        from reckon_sales_agent.agents.social import SocialError, _check

        client = self.client
        data = _check(client.session.post(f"{client.base}/{client.page_id}/photos",
                                          data={"caption": request.caption, "access_token": client.token},
                                          files={"source": ("post", request.media, request.mime_type or "image/png")},
                                          timeout=client.timeout), client.platform)
        post_id = data.get("post_id") or data.get("id")
        if not post_id:
            raise SocialError("Facebook Page: no post id returned.")
        return {"id": post_id, "url": f"https://www.facebook.com/{post_id}"}
