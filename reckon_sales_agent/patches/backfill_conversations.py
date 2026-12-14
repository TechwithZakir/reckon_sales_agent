"""Backfill for Conversations: display ids, a default inbox per channel, message-to-conversation links (CA1 fills this).

Step 0 registers it as a no-op so the patch name exists in patches.txt. The real patch must be idempotent and safe to
re-run on a copy of production data (docs/conversation-agent/design.md section 19).
"""


def execute():
    return None
