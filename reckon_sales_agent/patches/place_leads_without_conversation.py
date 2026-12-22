"""Second run of the conversations backfill: leads that wrote in before conversations existed (chat messages, no
conversation row) now get a conversation, so the Inbox lists the same people Home counts. Idempotent, deletes nothing."""

from __future__ import annotations


def execute() -> dict:
    from reckon_sales_agent.patches import backfill_conversations

    return backfill_conversations.execute()
