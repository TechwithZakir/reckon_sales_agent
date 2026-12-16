"""The adapter contract every channel implements, and what the stubs say (pure; HTTP goes through ``http.Transport``)."""

from __future__ import annotations

from collections.abc import Sequence

from reckon_sales_agent.providers.social.errors import ChannelError, failure
from reckon_sales_agent.providers.social.http import Transport
from reckon_sales_agent.providers.social.types import (
    AccountInfo,
    CommentRow,
    InsightRow,
    PostStatus,
    PublishResult,
    TokenSet,
    utc_now_iso,
)


class ChannelAdapter:
    """``publish_capability``: ``api`` (published through ``agents.social.client_for``), ``needs_review`` (documented
    stub until the platform approves the app or a paid plan exists) or ``manual`` (no official API)."""

    platform = ""
    slug = ""
    publish_capability = "manual"
    insights_capability = "api"
    comments_capability = "api"

    def __init__(self, account_id: str, token: str, transport: Transport | None = None, **options):
        self.account_id, self.token = str(account_id or ""), token or ""
        self.http = transport or Transport()
        self.options = options

    # --- health
    def check_account(self) -> str:
        raise NotImplementedError

    # --- publish: a stub says so in plain words and the caller makes the "post by hand" task
    def publish(self, text: str, **_kw) -> PublishResult:
        raise ChannelError(self.manual_message(), kind="review", manual=True)

    @property
    def publish_enabled(self) -> bool:
        """True only when the owner switched this channel's real publishing on after the platform approved the app."""
        return self.publish_capability == "api" or bool(self.options.get("allow_publish"))

    def _stub(self) -> ChannelError:
        return ChannelError(self.manual_message(), kind="review", manual=True)

    def post_status(self, post_id: str) -> PostStatus:
        raise NotImplementedError

    def manual_message(self) -> str:
        return f"{self.platform} cannot be posted to from here yet. Please post it by hand."

    # --- insights
    def fetch_insights(self, post_ids: Sequence[str], now: str | None = None) -> list[InsightRow]:
        raise NotImplementedError

    def fetch_comments(self, post_id: str, limit: int = 25) -> list[CommentRow]:
        return []

    # --- tokens
    def refresh_token(self, refresh_token: str, client_id: str, client_secret: str) -> TokenSet:
        raise failure(self.platform, "reconnect")

    def exchange_code(self, code: str, redirect_uri: str, client_id: str, client_secret: str,
                      verifier: str = "") -> TokenSet:
        raise failure(self.platform, "rejected")

    def identify(self, token: str) -> list[AccountInfo]:
        raise failure(self.platform, "rejected")

    @staticmethod
    def stamp(now: str | None) -> str:
        return now or utc_now_iso()


def vendor_upload_url(url: str, platform: str, suffixes: tuple[str, ...]) -> str:
    """An upload address the vendor's answer gave us: only https on the vendor's own domains is used."""
    from urllib.parse import urlparse

    parts = urlparse(str(url or ""))
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.username or parts.port not in (None, 443) or not any(
            host == s or host.endswith("." + s) for s in suffixes):
        raise ChannelError(f"{platform} gave an upload address we do not trust. Nothing was sent.", kind="rejected")
    return url


def chunks(items: Sequence[str], size: int):
    items = [str(i) for i in items if i]
    for start in range(0, len(items), size):
        yield items[start:start + size]
