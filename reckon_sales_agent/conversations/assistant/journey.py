"""Where a customer stands, shared by the reply writer and the sales and after-sales work. Frozen contract (lead).

The reply writer calls ``context`` before it writes and ``after_reply`` once a reply is stored. Both work for every
channel. Neither may raise: a failure here must never stop a reply.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Stage = Literal["new", "in_deal", "customer"]


@dataclass(frozen=True)
class Journey:
    stage: Stage = "new"
    summary: str = ""       # short history of this person for the writer: facts from our records only, no secrets
    next_step: str = ""     # what the conversation should move towards now


def context(company: str, conversation: str) -> Journey:
    """The person's stage, history and next step. Until built: a new contact with nothing known."""
    return Journey()


def after_reply(company: str, conversation: str, message: str, reply: str) -> None:
    """Move the sale on after an exchange (lead, deal stage, meeting, follow-up). Until built: nothing happens."""
    return None
