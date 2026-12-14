"""Conversations errors (contracts.md). Lead-owned. Plain messages: no tokens, signed URLs or message bodies."""

from reckon_sales_agent.contracts.errors import BudgetExceeded, SalesAgentError


class ChannelError(SalesAgentError):
    code = "channel_error"


class ChannelNotAvailable(ChannelError):  # for example Telegram until it is built
    code = "channel_not_available"


class InvalidToken(SalesAgentError):  # one uniform message for forged, expired, wrong-inbox and revoked tokens
    code = "invalid_token"


class QuotaExceeded(BudgetExceeded):  # the support AI limit: the assistant hands over to a person
    code = "quota_exceeded"
