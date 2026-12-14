"""Conversation rules: pure matching and the closed action list; macros run the same actions. Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    RuleSpec,
)

ACTIONS = ("assign_agent", "assign_team", "add_label", "remove_label", "set_priority", "snooze", "resolve",
           "send_template_message", "add_private_note", "notify_team", "send_webhook", "set_attribute", "mark_pending",
           "run_assistant")  # closed list, design 5.4


def matches(rule: RuleSpec, facts: dict) -> bool:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def run(company: str, event: str, conversation: str, message: str | None = None, depth: int = 0) -> list[str]:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def run_macro(company: str, conversation: str, macro: str, actor: str) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def validate_action(action: str, params: dict) -> dict:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
