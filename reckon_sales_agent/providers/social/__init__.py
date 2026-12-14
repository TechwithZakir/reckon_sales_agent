"""Social channel adapters: Facebook Page, Instagram, LinkedIn, X, TikTok, YouTube Shorts.

Typed, with a deterministic fake each (``fakes.py``). HTTP only here (through ``http.Transport``); adapters never touch
``frappe.db``: the callers (``agents/social_agent.py``, ``agents/social_connect.py``) read and write records.
"""

from reckon_sales_agent.providers.social.base import ChannelAdapter
from reckon_sales_agent.providers.social.errors import ChannelError, SocialError, map_failure
from reckon_sales_agent.providers.social.registry import CHANNELS, adapter_for, slug_for
from reckon_sales_agent.providers.social.types import (
           AccountInfo,
           CommentRow,
           InsightRow,
           PublishResult,
           TokenSet,
)

__all__ = ["CHANNELS", "AccountInfo", "ChannelAdapter", "ChannelError", "CommentRow", "InsightRow", "PublishResult",
           "SocialError", "TokenSet", "adapter_for", "map_failure", "slug_for"]
