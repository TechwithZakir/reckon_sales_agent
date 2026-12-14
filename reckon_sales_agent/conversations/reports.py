"""Reports: Company-scoped aggregators and CSV rows with formula-injection escaping. Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from reckon_sales_agent.conversations.types import (
    UserCtx,
)


def overview(company: str, ctx: UserCtx, start: datetime, end: datetime) -> dict:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def by_dimension(company: str, ctx: UserCtx, dimension: Literal['agent', 'team', 'label', 'channel', 'inbox'], start: datetime, end: datetime) -> list[dict]:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def csv_rows(rows: list[dict]) -> list[list[str]]:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
