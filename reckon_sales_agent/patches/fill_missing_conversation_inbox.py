"""Old conversations made by the campaign-reply path had no inbox, so only admins and managers saw them. Every conversation
without an inbox is filed in its Company's default inbox for the channel it came by (made with a plain name when the Company
has none) and numbered. Same idempotent backfill as before; nothing is deleted and nothing already filled is changed."""

from __future__ import annotations


def execute() -> dict:
    from reckon_sales_agent.patches import backfill_conversations

    return backfill_conversations.execute()
