"""The outreach gate: allow, warn or block a first contact according to the Company's policy (pure)."""

from __future__ import annotations

from dataclasses import dataclass, field

from reckon_sales_agent.dataprotection.classify import Classification
from reckon_sales_agent.dataprotection.policy import Policy


@dataclass
class Decision:
    action: str = "allow"  # allow | warn | block
    reasons: list[str] = field(default_factory=list)

    @property
    def allowed(self) -> bool:
        return self.action != "block"

    def to_dict(self) -> dict:
        return {"action": self.action, "reasons": list(self.reasons)}


def decide(policy: Policy, c: Classification, *, do_not_contact: bool = False, suppressed: bool = False,
           notice_ready: bool = False) -> Decision:
    """Blocking reasons win over warnings. ``notice_ready`` says the first message carries the notice and an opt-out."""
    block: list[str] = []
    warn: list[str] = []
    if do_not_contact:
        block.append("This person or business asked not to be contacted.")
    if suppressed:
        block.append("The contact is on the do-not-contact list.")
    if c.contact_type == "sole_trader":
        if policy.sole_trader_route == "block":
            block.append("This looks like a person, not a company, and your policy blocks that.")
        elif policy.sole_trader_route == "review":
            warn.append("This looks like a person, not a company. Check the reason for contacting them.")
    if c.country and not c.in_scope:
        (block if policy.block_out_of_scope else warn).append(
            f"{c.country} is outside the countries you chose to contact.")
    if not c.country:
        warn.append("The country is not known.")
    if policy.require_notice and not notice_ready:
        warn.append("The first message must say where you found their details and how to opt out.")
    if block:
        return Decision("block", block + warn)
    return Decision("warn" if warn else "allow", warn)
