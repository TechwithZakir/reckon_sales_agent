"""Second run of the corrected ``mark_erased_conversations`` logic, for a site where the first version already ran."""

from __future__ import annotations


def execute() -> dict:
    from reckon_sales_agent.patches import mark_erased_conversations

    return mark_erased_conversations.execute()
