"""Notes, activity lines, human and assistant replies, drafts and delivery. Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    AssistantAnswer,
    AttachmentRef,
    SendDecision,
    SendOutcome,
    SendResult,
)


def add_note(company: str, conversation: str, actor: str, text: str, mentions: tuple[str, ...] = ()) -> str:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def add_activity(company: str, conversation: str, text: str, actor: str | None = None) -> str:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def send_reply(company: str, conversation: str, actor: str, text: str, attachments: tuple[AttachmentRef, ...] = (), reply_to: str | None = None) -> SendOutcome:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def queue_assistant_reply(company: str, conversation: str, answer: AssistantAnswer, decision: SendDecision) -> SendOutcome:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def approve_draft(company: str, message: str, actor: str, edited_text: str | None = None) -> SendOutcome:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def discard_draft(company: str, message: str, actor: str) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def deliver(company: str, message: str) -> SendResult:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def retry_delivery(company: str, message: str, actor: str) -> SendOutcome:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def preview_text(text: str, limit: int = 140) -> str:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def sanitise_html(html: str) -> str:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
