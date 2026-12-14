"""In-memory fakes of the Conversations contracts (docs/conversation-agent/contracts.md). Lead-owned.

No Frappe, no network, no clock: every sprint's tests import from here so they run on any machine. A fake enforces the
same rules the real thing must (Company on every call, uniform errors, no tokens in results), so a test that passes
against a fake cannot hide a tenancy mistake.
"""
from __future__ import annotations

import sys
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.contracts.errors import PermissionDenied  # noqa: E402
from reckon_sales_agent.conversations.errors import ChannelError, ChannelNotAvailable  # noqa: E402
from reckon_sales_agent.conversations.types import (  # noqa: E402
    AttachmentRef,
    ChannelCapabilities,
    ChannelHealth,
    ChannelType,
    ConversationRef,
    ConvEvent,
    InboundMessage,
    InboxRef,
    OutboundMessage,
    RawInbound,
    ReplyWindow,
    SendResult,
)

UTC = timezone.utc


class FakeClock:
    """``clock()`` returns a fixed time that only moves when the test says so."""

    def __init__(self, start: datetime | None = None):
        self.now = start or datetime(2026, 12, 14, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> datetime:
        self.now += timedelta(**kwargs)
        return self.now


def make_inbound(**overrides) -> InboundMessage:
    base = dict(channel="Website", inbox="INBOX-1", external_id="ext-1", thread_ref="visitor-1", sender_ref="visitor-1",
                sender_name="Visitor", sender_email=None, sender_phone=None, text="Hello", html=None,
                at=datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
    base.update(overrides)
    return InboundMessage(**base)


class FakeChannelAdapter:
    """Implements channels.base.ChannelAdapter. Scripted inbound messages in, recorded sends out."""

    def __init__(self, channel_type: ChannelType = "Website", window_hours: int | None = None, attachments: bool = False):
        self.channel_type = channel_type
        self.capabilities = ChannelCapabilities(attachments=attachments, reply_window_hours=window_hours,
                                                templates=window_hours is not None, typing=False, read_receipts=False)
        self.sent: list[OutboundMessage] = []
        self.inbound: list[InboundMessage] = []
        self.valid_signature = True
        self.fail_next: SendResult | None = None
        self.unavailable = False
        self._n = 0

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool:
        return self.valid_signature

    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]:
        if self.unavailable:
            raise ChannelNotAvailable("This channel is not available yet.")
        out, self.inbound = self.inbound, []
        return out

    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult:
        if self.unavailable:
            raise ChannelNotAvailable("This channel is not available yet.")
        if self.fail_next is not None:
            result, self.fail_next = self.fail_next, None
            return result
        self.sent.append(message)
        self._n += 1
        return SendResult(ok=True, external_id=f"fake-out-{self._n}", error=None)

    def health(self, inbox: InboxRef) -> ChannelHealth:
        return ChannelHealth(ok=not self.unavailable, detail="Connected" if not self.unavailable else "Not available",
                             checked_at=datetime(2026, 12, 14, 9, 0, tzinfo=UTC))

    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow:
        hours = self.capabilities.reply_window_hours
        if hours is None or conversation.last_inbound_at is None:
            return ReplyWindow(open=True, reason=None, needs_template=False)
        if now - conversation.last_inbound_at <= timedelta(hours=hours):
            return ReplyWindow(open=True, reason=None, needs_template=False)
        return ReplyWindow(open=False, reason="The reply window has closed. Send an approved template.",
                           needs_template=True)


class FakeAdapterRegistry:
    """Stands in for channels.base.get_adapter / register_adapter."""

    def __init__(self):
        self._adapters: dict[str, FakeChannelAdapter] = {}

    def register_adapter(self, adapter) -> None:
        self._adapters[adapter.channel_type] = adapter

    def get_adapter(self, channel_type: ChannelType):
        try:
            return self._adapters[channel_type]
        except KeyError:
            raise ChannelError("This channel is not set up.") from None


class FakeDrive:
    """upload_inbound_attachment / open_attachment, keyed by Company. A file of one Company is never readable by another."""

    def __init__(self):
        self.files: dict[str, tuple[str, str, bytes]] = {}   # id -> (company, mime, data)
        self.file_rows_created = 0                            # must stay 0: customer media never goes to a Frappe File
        self.unavailable = False
        self._n = 0

    def upload_inbound_attachment(self, company: str, name: str, mime: str, stream) -> AttachmentRef:
        if self.unavailable:
            raise ChannelError("Google Drive is not available right now.")
        data = stream if isinstance(stream, bytes) else stream.read()
        self._n += 1
        drive_id = f"drive-{self._n}"
        self.files[drive_id] = (company, mime, data)
        return AttachmentRef(drive_file_id=drive_id, name=name, mime=mime, size=len(data), scan_state="Skipped")

    def open_attachment(self, company: str, drive_file_id: str) -> Iterator[bytes]:
        owner, _mime, data = self.files.get(drive_file_id, (None, None, b""))
        if owner != company:
            raise PermissionDenied("You cannot open this file.")
        yield data


class FakeLLM:
    """Scripted ``complete_json`` (the providers.llm.LLMProvider shape). Records every call; raises when the script is empty."""

    def __init__(self, replies: list | None = None):
        self.replies = list(replies or [])
        self.calls: list[dict] = []
        self.fail_with: Exception | None = None

    def complete_json(self, system: str, user: str, schema: dict, max_tokens: int = 4000) -> dict:
        self.calls.append({"system": system, "user": user, "schema": schema, "max_tokens": max_tokens})
        if self.fail_with is not None:
            raise self.fail_with
        if not self.replies:
            raise AssertionError("FakeLLM was called more often than the test scripted")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeRealtime:
    """Stands in for realtime.publish: records (company, event) and who may receive it."""

    def __init__(self, permitted=None):
        self.published: list[tuple[str, ConvEvent]] = []
        self._permitted = permitted or (lambda company, event: ())

    def publish(self, company: str, event: ConvEvent) -> None:
        self.published.append((company, event))

    def recipients(self, company: str, event: ConvEvent) -> tuple[str, ...]:
        return tuple(self._permitted(company, event))
